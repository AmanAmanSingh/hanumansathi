import asyncio
import json
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import aclosing
from contextvars import copy_context
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from threading import Lock
from uuid import UUID
from anyio import from_thread
from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect
from app.Prompts import ANSWER_GUIDANCE_PROMPT, CONVERSATION_SUMMARY_PROMPT
from app.ai.contracts import PromptMetadata, format_preferred_name
from app.ai.history import (
    HISTORY_GAP_NOTICE,
    MAX_SUMMARY_TOKENS,
    MESSAGE_OVERHEAD_TOKENS,
    SUMMARY_TRIGGER_TOKENS,
    SUMMARY_RETAIN_TOKENS,
    SUMMARY_BATCH_TOKENS,
    count_tokens,
    trim_to_tokens,
)
from app.ai.profile_tool import GET_MY_PROFILE_TOOL
from app.ai.source_tool import SEARCH_SOURCES_TOOL
from app.config import get_settings
from app.repository.chat_repository import ChatRepository
from app.services.ai_service import AIService
from app.services.user_service import UserService
from app.shared.request_logging import get_request_id

logger = logging.getLogger(__name__)

_summary_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="chat-summary")
_summary_jobs: dict[UUID, int] = {}
_summary_jobs_lock = Lock()
_MAX_SUMMARY_JOBS = 32
CHAT_ERROR_MESSAGE = "Something went wrong. Please try again."


@dataclass(frozen=True)
class SummaryPlan:
    target: int | None
    stored: int
    covered: int
    unsummarized_tokens: int
    summary_tokens: int
    history_budget: int
    retain_budget: int
    token_counts_complete: bool


def log_chat_failure(operation: str, exc: BaseException) -> None:
    provider = get_settings().AI_PROVIDER.strip().lower()
    if provider not in {"openai", "mock"}:
        provider = "invalid"
    logger.warning("%s failed | request_id=%s provider=%s error=%s", operation, get_request_id(), provider, type(exc.__cause__ or exc).__name__)


def _check_connected(is_disconnected: Callable[[], Awaitable[bool]]) -> None:
    from_thread.check_cancelled()
    if from_thread.run(is_disconnected):
        raise ClientDisconnect()
    from_thread.check_cancelled()


def _optional_metadata(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value if value and value.casefold() != "string" else None


def _first_name(value: object) -> str | None:
    name = _optional_metadata(value)
    return name.split()[0] if name else None


def _history_exchanges(messages: list[dict]) -> list[tuple[int, int, int]]:
    """Exchange start/end indexes and estimated tokens, including legacy consecutive user messages."""
    exchanges = []
    start = tokens = 0
    for index, message in enumerate(messages):
        if index > start and message["role"] == "user" and messages[index - 1]["role"] == "assistant":
            exchanges.append((start, index, tokens))
            start, tokens = index, 0
        tokens += count_tokens(message["content"]) + MESSAGE_OVERHEAD_TOKENS
    if messages:
        exchanges.append((start, len(messages), tokens))
    return exchanges


def _select_recent_history(
    messages: list[dict], exchanges: list[tuple[int, int, int]], budget: int,
) -> tuple[list[dict], int]:
    start = len(messages)
    history_tokens = 0
    for exchange_start, _, cost in reversed(exchanges):
        if history_tokens + cost > budget:
            break
        start = exchange_start
        history_tokens += cost
    return messages[start:], history_tokens


def _empty_reply_details() -> dict:
    return {
        "lesson": "",
        "practices": [],
        "follow_up_questions": [],
        "scripture_reference": None,
        "is_verified_scripture": False,
    }


def _reply_details(reply: dict) -> dict:
    details = _empty_reply_details()
    reference = reply.get("scripture_reference")
    if reply.get("is_verified_scripture") is True and isinstance(reference, dict) and all(
        isinstance(reference.get(key), str) and reference[key].strip() for key in ("title", "reference", "verse")
    ):
        details["scripture_reference"] = {key: reference[key] for key in ("title", "reference", "verse")}
        details["is_verified_scripture"] = True
    questions = reply.get("follow_up_questions")
    if isinstance(questions, list):
        details["follow_up_questions"] = [question for question in questions if isinstance(question, str) and question.strip()][:2]
    return details


def _serialize_message(message: dict) -> dict:
    if message["role"] != "assistant":
        return message
    details = message["response_data"]
    if not isinstance(details, dict):
        details = {}
    metadata = message["metadata"]
    if isinstance(metadata, dict):
        metadata = {
            key: _optional_metadata(value) if key in {"locale", "category"} else value
            for key, value in metadata.items()
        }
    return {
        **message,
        # Existing clients can still read the answer from response_data.
        "response_data": {**details, **_reply_details(details), "answer": message["content"]},
        "metadata": metadata,
    }


class ChatService:
    def __init__(self, repo: ChatRepository, ai_service: AIService, user_service: UserService):
        self.repo = repo
        self.ai_service = ai_service
        self.user_service = user_service
        # Extra framing covers language, retrieval instructions and chat roles.
        self._prompt_tokens = count_tokens(ANSWER_GUIDANCE_PROMPT)
        self._tool_tokens = 0
        self._tool_reserve = 0
        self._system_tokens = self._prompt_tokens + 64
        if get_settings().AI_PROVIDER.strip().lower() == "openai":
            # Reserve room for the tool definition and a small tool exchange.
            self._tool_tokens = count_tokens(json.dumps([GET_MY_PROFILE_TOOL, SEARCH_SOURCES_TOOL]))
            self._tool_reserve = 384
            self._system_tokens += self._tool_tokens + self._tool_reserve

    def create_conversation(self, user_id: UUID, title: str | None, category: str | None) -> dict:
        conversation = self.repo.create_conversation(
            user_id, _optional_metadata(title) or "New conversation", _optional_metadata(category),
        )
        if conversation is None:
            raise HTTPException(status_code=403, detail="Account is disabled")
        return conversation

    def list_conversations(self, user_id: UUID, limit: int, before=None) -> list[dict]:
        return self.repo.list_conversations(user_id, limit, before)

    def get_conversation(
        self, conversation_id: UUID, user_id: UUID,
        limit: int | None = None, before: datetime | None = None,
    ) -> dict:
        conversation = self.repo.get_conversation(conversation_id, user_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        conversation["messages"] = [
            _serialize_message(message) for message in self.repo.get_messages(conversation_id, limit, before)
        ]
        return conversation

    def resolve_conversation(self, user_id: UUID, conversation_id: UUID | None, category: str | None) -> dict:
        """Used by the streaming endpoint: creates a conversation when none is
        given, otherwise verifies the caller owns the existing one."""
        if conversation_id is None:
            return self.create_conversation(user_id, None, category)
        conversation = self.repo.get_conversation(conversation_id, user_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return conversation

    def rename_conversation(self, conversation_id: UUID, user_id: UUID, title: str) -> dict:
        updated = self.repo.rename_conversation(conversation_id, user_id, title)
        if updated is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return updated

    def delete_conversation(self, conversation_id: UUID, user_id: UUID) -> None:
        deleted = self.repo.delete_conversation(conversation_id, user_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Conversation not found")

    def _prepare_history(
        self, conversation_id: UUID, content: str, profile_tokens: int = 0,
    ) -> tuple[str | None, tuple[dict[str, str], ...], SummaryPlan, int]:
        settings = get_settings()
        history = self.repo.get_prompt_history(conversation_id, settings.AI_HISTORY_TOKEN_BUDGET // MESSAGE_OVERHEAD_TOKENS)
        if history is None:
            raise HTTPException(status_code=404, detail="Conversation not found")

        question_tokens = count_tokens(content)
        output_reserve = settings.OPENAI_MAX_TOKENS
        # Output consumes model context, not the independently configured input target.
        input_limit = min(settings.AI_INPUT_TOKEN_BUDGET, settings.model_context_window - output_reserve)
        summary = trim_to_tokens(history["summary"] or "", MAX_SUMMARY_TOKENS)
        summary_tokens = count_tokens(summary)
        available = input_limit - self._system_tokens - question_tokens - profile_tokens - summary_tokens
        if available < 0:
            logger.warning("CHAT_BUDGET_REJECT request_id=%s reason=input_limit input_limit=%s question_tokens=%s", get_request_id(), input_limit, question_tokens)
            raise HTTPException(status_code=422, detail="Message exceeds the available AI input budget.")
        covered = history["summary_message_count"]
        total = history["message_count"]
        messages = history["messages"]
        exchanges = _history_exchanges(messages)
        unfetched = max(0, total - covered - len(messages))
        # The bounded query can omit a legacy backlog. Every omitted row costs
        # at least the message framing tokens; report a lower bound in that case.
        unsummarized_tokens = sum(cost for _, _, cost in exchanges) + unfetched * MESSAGE_OVERHEAD_TOKENS
        selectable = exchanges[1:] if unfetched else exchanges
        history_budget = min(settings.AI_HISTORY_TOKEN_BUDGET, available)
        recent, history_tokens = _select_recent_history(messages, selectable, history_budget)
        overflow = total - covered - len(recent)
        gap_tokens = 0
        if overflow > 0:
            # Keep the gap visible to the model when a pending summary cannot yet
            # represent every original message. Never delete or rewrite those messages.
            gap_tokens = count_tokens(HISTORY_GAP_NOTICE) + MESSAGE_OVERHEAD_TOKENS
            if available < gap_tokens:
                logger.warning("CHAT_BUDGET_REJECT request_id=%s reason=insufficient_gap_notice_space", get_request_id())
                raise HTTPException(status_code=422, detail="Message leaves insufficient room for conversation context.")
            if history_tokens + gap_tokens > available:
                history_budget = min(history_budget, available - gap_tokens)
                recent, history_tokens = _select_recent_history(messages, selectable, history_budget)
                overflow = total - covered - len(recent)
            logger.warning(
                "CHAT_HISTORY_GAP request_id=%s omitted=%s start=%s end=%s reason=input_budget",
                get_request_id(), overflow, covered + 1, total - len(recent),
            )
        threshold = min(SUMMARY_TRIGGER_TOKENS, history_budget)
        summary_job = None
        reason = "below_threshold"
        retained_tokens = history_tokens
        aged_tokens = 0
        retain_budget = min(SUMMARY_RETAIN_TOKENS, history_budget, max(0, available - (MAX_SUMMARY_TOKENS - summary_tokens)))
        if total > covered and (overflow > 0 or unsummarized_tokens >= threshold):
            reason = "context_budget" if overflow > 0 or threshold < SUMMARY_TRIGGER_TOKENS else "token_threshold"
            # Leave headroom for the updated summary and keep the latest complete
            # exchange even when it alone exceeds the usual retention target.
            selection_budget = retain_budget
            if selectable and selection_budget < selectable[-1][2] <= history_budget:
                selection_budget = selectable[-1][2]
            retained, retained_tokens = _select_recent_history(messages, selectable, selection_budget)
            target = total - len(retained)
            # Never consume a trailing unanswered legacy user exchange.
            if not retained and exchanges and messages[-1]["role"] != "assistant":
                start, end, retained_tokens = exchanges[-1]
                target = total - (end - start)
            if target > covered:
                summary_job = target
                aged_tokens = unsummarized_tokens - retained_tokens
            else:
                reason = "no_older_complete_exchange"
        recent_users = sum(message["role"] == "user" for message in recent)
        recent_assistants = sum(message["role"] == "assistant" for message in recent)
        estimated_input = self._system_tokens - self._tool_reserve + profile_tokens + summary_tokens + history_tokens + question_tokens + gap_tokens
        logger.info(
            "CHAT_CONTEXT request_id=%s model=%s stored=%s summarized=%s recent=%s recent_user=%s recent_assistant=%s "
            "estimated_system=%s estimated_tools=%s estimated_summary=%s estimated_history=%s estimated_question=%s "
            "estimated_profile=%s estimated_framing=%s estimated_gap_notice=%s estimated_input=%s tool_exchange_reserve=%s "
            "output_reserve=%s budget_limit=%s history_limit=%s history_budget=%s model_context_limit=%s overflow=%s "
            "unsummarized_tokens=%s unsummarized_tokens_complete=%s",
            get_request_id(), settings.OPENAI_MODEL, total, covered, len(recent), recent_users, recent_assistants,
            self._prompt_tokens, self._tool_tokens, summary_tokens, history_tokens, question_tokens, profile_tokens,
            64, gap_tokens, estimated_input, self._tool_reserve, output_reserve, input_limit,
            settings.AI_HISTORY_TOKEN_BUDGET, history_budget, settings.model_context_window, overflow,
            unsummarized_tokens, unfetched == 0,
        )
        logger.info(
            "SUMMARY_TRIGGER request_id=%s planned=%s reason=%s count_before=%s target=%s unsummarized_tokens=%s "
            "summary_tokens=%s threshold=%s aged_tokens=%s retained_tokens=%s token_counts_complete=%s",
            get_request_id(), summary_job is not None, reason, covered, summary_job, unsummarized_tokens,
            summary_tokens, threshold, aged_tokens, retained_tokens, unfetched == 0,
        )
        plan = SummaryPlan(
            target=summary_job, stored=total, covered=covered, unsummarized_tokens=unsummarized_tokens,
            summary_tokens=summary_tokens, history_budget=history_budget, retain_budget=retain_budget,
            token_counts_complete=unfetched == 0,
        )
        return summary or None, tuple(recent), plan, overflow

    def _queue_summary_after_turn(self, conversation_id: UUID, metadata: PromptMetadata, plan: SummaryPlan, content: str, answer: str) -> None:
        target = plan.target or plan.covered
        new_turn_tokens = count_tokens(content) + count_tokens(answer) + 2 * MESSAGE_OVERHEAD_TOKENS
        total_tokens = plan.unsummarized_tokens + new_turn_tokens
        threshold = min(SUMMARY_TRIGGER_TOKENS, plan.history_budget)
        if total_tokens >= threshold:
            messages = list(metadata.recent_turns)
            exchanges = _history_exchanges(messages)
            retained, retained_tokens = _select_recent_history(messages, exchanges, max(0, plan.retain_budget - new_turn_tokens))
            # Plan only within the original snapshot so concurrent appends and
            # this newly committed exchange are never accidentally aged out.
            candidate = plan.stored - len(retained)
            if not retained and exchanges and messages[-1]["role"] != "assistant":
                start, end, retained_tokens = exchanges[-1]
                candidate = plan.stored - (end - start)
            if candidate > target:
                target = candidate
                logger.info(
                    "SUMMARY_TRIGGER request_id=%s phase=after_commit planned=True reason=%s count_before=%s target=%s "
                    "unsummarized_tokens=%s summary_tokens=%s threshold=%s aged_tokens=%s retained_tokens=%s snapshot_complete=%s",
                    get_request_id(), "context_budget" if threshold < SUMMARY_TRIGGER_TOKENS else "token_threshold",
                    plan.covered, target, total_tokens, plan.summary_tokens, threshold, total_tokens - retained_tokens - new_turn_tokens,
                    retained_tokens + new_turn_tokens, plan.token_counts_complete,
                )
        if target > plan.covered:
            self._enqueue_summary(conversation_id, target)

    def _enqueue_summary(self, conversation_id: UUID, target: int) -> None:
        with _summary_jobs_lock:
            queued = _summary_jobs.get(conversation_id)
            if queued is not None:
                _summary_jobs[conversation_id] = max(target, queued)
                logger.info("SUMMARY_COALESCED request_id=%s target=%s", get_request_id(), _summary_jobs[conversation_id])
                return
            if len(_summary_jobs) >= _MAX_SUMMARY_JOBS:
                logger.info("SUMMARY_SKIPPED request_id=%s reason=queue_full", get_request_id())
                return
            _summary_jobs[conversation_id] = target
            try:
                _summary_executor.submit(copy_context().run, self._run_summary_job, conversation_id)
                logger.info("SUMMARY_QUEUED request_id=%s target=%s", get_request_id(), target)
            except RuntimeError:
                del _summary_jobs[conversation_id]
                logger.warning("SUMMARY_SKIPPED request_id=%s reason=executor_unavailable", get_request_id())

    def _run_summary_job(self, conversation_id: UUID) -> None:
        while True:
            with _summary_jobs_lock:
                target = _summary_jobs[conversation_id]
            logger.info("SUMMARY_JOB_START request_id=%s target=%s", get_request_id(), target)
            try:
                self.summarize_history(conversation_id, target)
            except Exception as exc:
                log_chat_failure("Conversation summary", exc)
            with _summary_jobs_lock:
                if _summary_jobs[conversation_id] == target:
                    del _summary_jobs[conversation_id]
                    return

    def summarize_history(self, conversation_id: UUID, target: int) -> None:
        """Process a claimed history prefix. A durable worker can call this with the same job data."""
        with self.repo.summary_session(conversation_id) as cur:
            state = self.repo.get_summary_state(cur, conversation_id)
            if state is None:
                logger.info("SUMMARY_SKIPPED request_id=%s reason=conversation_unavailable", get_request_id())
                return
            summary = state["summary"]
            covered = state["summary_message_count"]
            preferred_name = _first_name(state.get("user_name"))
            if covered >= target:
                logger.info("SUMMARY_SKIPPED request_id=%s reason=already_covered count=%s", get_request_id(), covered)
            while covered < target:
                remaining = target - covered
                limit = min(remaining, SUMMARY_BATCH_TOKENS // MESSAGE_OVERHEAD_TOKENS)
                # Normally the token-sized prefix fits one call. Expand the bounded
                # read only if a large legacy exchange crosses the fetch boundary.
                while True:
                    messages = self.repo.get_messages_range(cur, conversation_id, covered, limit + 1)
                    if len(messages) < limit:
                        logger.info("SUMMARY_SKIPPED request_id=%s reason=missing_messages count=%s", get_request_id(), covered)
                        return
                    exchanges = _history_exchanges(messages)
                    if exchanges[0][1] <= limit or limit == remaining:
                        break
                    limit = min(remaining, limit * 2)

                context_room = get_settings().model_context_window - MAX_SUMMARY_TOKENS - count_tokens(CONVERSATION_SUMMARY_PROMPT) - count_tokens(summary or "") - 64
                size = batch_tokens = 0
                for _, end, cost in exchanges:
                    if end > limit or messages[end - 1]["role"] != "assistant":
                        break
                    if batch_tokens + cost > context_room or (size and batch_tokens + cost > SUMMARY_BATCH_TOKENS):
                        break
                    size, batch_tokens = end, batch_tokens + cost
                    if batch_tokens >= SUMMARY_BATCH_TOKENS:
                        break
                if not size:
                    logger.warning("SUMMARY_SKIPPED request_id=%s reason=incomplete_or_oversized_exchange count=%s", get_request_id(), covered)
                    return

                logger.info("SUMMARY_BATCH_START request_id=%s start=%s end=%s size=%s count_before=%s aged_tokens=%s", get_request_id(), covered + 1, covered + size, size, covered, batch_tokens)
                try:
                    updated = self.ai_service.summarize(summary, messages[:size], preferred_name)
                    updated = trim_to_tokens(updated.strip(), MAX_SUMMARY_TOKENS)
                    if not updated:
                        raise RuntimeError("Summary provider returned an empty result")
                except Exception as exc:
                    logger.warning("SUMMARY_FAILURE request_id=%s count=%s->%s error=%s", get_request_id(), covered, covered, type(exc).__name__)
                    raise
                try:
                    saved = self.repo.update_summary(cur, conversation_id, updated, covered, covered + size)
                except Exception as exc:
                    logger.warning("SUMMARY_FAILURE request_id=%s count_before=%s count_after=unconfirmed error=%s", get_request_id(), covered, type(exc).__name__)
                    raise
                if not saved:
                    logger.warning("SUMMARY_SKIPPED request_id=%s reason=state_changed count_before=%s", get_request_id(), covered)
                    return
                logger.info("SUMMARY_SUCCESS request_id=%s count=%s->%s aged_tokens=%s summary_tokens=%s", get_request_id(), covered, covered + size, batch_tokens, count_tokens(updated))
                summary = updated
                covered += size

    def _prompt_metadata(
        self, conversation: dict, user: dict, content: str,
        category: str | None, locale: str | None,
    ) -> tuple[PromptMetadata, SummaryPlan]:
        preferred_name = _first_name(user.get("name"))
        profile_tokens = (
            count_tokens(format_preferred_name(preferred_name)) + MESSAGE_OVERHEAD_TOKENS if preferred_name else 0
        )
        summary, recent, summary_job, omitted_history_count = self._prepare_history(conversation["id"], content, profile_tokens)
        metadata = PromptMetadata(
            locale=_optional_metadata(locale) or _optional_metadata(user.get("preferred_language")) or "hi-Latn",
            category=_optional_metadata(category) or _optional_metadata(conversation.get("category")),
            conversation_id=str(conversation["id"]),
            recent_turns=recent,
            conversation_summary=summary,
            preferred_first_name=preferred_name,
            profile_lookup=partial(self.user_service.get_my_profile, UUID(str(user["id"]))),
            omitted_history_count=omitted_history_count,
        )
        return metadata, summary_job

    def _save_reply(
        self, conversation_id: UUID, user_id: UUID, content: str,
        reply: dict, metadata: PromptMetadata, summary_job: SummaryPlan,
        *, streamed: bool = False, is_disconnected: Callable[[], Awaitable[bool]] | None = None,
    ) -> dict:
        answer = reply.get("answer")
        if not isinstance(answer, str) or not answer.strip():
            raise RuntimeError("AI returned an empty or invalid answer")
        before_commit = partial(_check_connected, is_disconnected) if is_disconnected is not None else None
        if before_commit is not None:
            before_commit()
        message_metadata: dict[str, str | bool | None] = {
            "locale": metadata.locale,
            "category": metadata.category,
            "provider": get_settings().AI_PROVIDER.strip().lower(),
        }
        if streamed:
            message_metadata["interrupted"] = False
        title = content[:157] + ("..." if len(content) > 157 else "")
        turn = self.repo.save_turn(
            conversation_id, user_id, content, answer, _reply_details(reply), message_metadata, title,
            before_commit=before_commit,
        )
        if turn is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        saved_turn = {**turn, "assistant_message": _serialize_message(turn["assistant_message"])}
        details = saved_turn["assistant_message"]["response_data"]
        logger.info(
            "Chat turn committed | request_id=%s streamed=%s verified_scripture=%s follow_ups=%s",
            get_request_id(), streamed, details["is_verified_scripture"], len(details["follow_up_questions"]),
        )
        try:
            self._queue_summary_after_turn(conversation_id, metadata, summary_job, content, answer)
        except Exception as exc:
            log_chat_failure("Summary scheduling", exc)
        return saved_turn

    def send_message(
        self, conversation_id: UUID, user: dict, body,
        *, is_disconnected: Callable[[], Awaitable[bool]] | None = None,
    ) -> dict:
        try:
            conversation = self.repo.get_conversation(conversation_id, user["id"])
            if conversation is None:
                raise HTTPException(status_code=404, detail="Conversation not found")
            metadata, summary_job = self._prompt_metadata(conversation, user, body.content, body.category, body.locale)
            if is_disconnected is not None:
                _check_connected(is_disconnected)
            reply = self.ai_service.respond(body.content, metadata)
            return self._save_reply(
                conversation_id, user["id"], body.content, reply, metadata, summary_job,
                is_disconnected=is_disconnected,
            )
        except ClientDisconnect as exc:
            log_chat_failure("Chat request", exc)
            raise HTTPException(status_code=499, detail="Client disconnected") from None
        except HTTPException:
            raise
        except Exception as exc:
            log_chat_failure("Chat request", exc)
            raise HTTPException(status_code=503, detail=CHAT_ERROR_MESSAGE) from None

    async def stream_message(
        self, conversation: dict, user: dict, content: str,
        category: str | None, locale: str | None,
        is_disconnected: Callable[[], Awaitable[bool]] | None = None,
    ) -> AsyncGenerator[dict, None]:
        """Stream answer text and commit the turn after receiving a complete reply."""
        conversation_id = conversation["id"]
        try:
            yield {
                "event": "conversation",
                "data": {"id": str(conversation_id), "title": conversation["title"]},
            }
            metadata, summary_job = await run_in_threadpool(
                self._prompt_metadata, conversation, user, content, category, locale,
            )
            if is_disconnected is not None and await is_disconnected():
                raise ClientDisconnect()
            final_payload = None
            async with aclosing(self.ai_service.stream(content, metadata)) as events:
                async for event in events:
                    if is_disconnected is not None and await is_disconnected():
                        raise ClientDisconnect()
                    if final_payload is not None:
                        raise RuntimeError("AI stream continued after the final reply")
                    if event["type"] == "chunk":
                        yield {"event": "chunk", "data": {"text": event["text"]}}
                    elif event["type"] == "final":
                        final_payload = event["data"]
            if final_payload is None:
                raise RuntimeError("AI stream ended without a complete reply")
            if is_disconnected is not None and await is_disconnected():
                raise ClientDisconnect()
            turn = await run_in_threadpool(
                self._save_reply, conversation_id, user["id"], content, final_payload, metadata, summary_job,
                streamed=True, is_disconnected=is_disconnected,
            )
        except ClientDisconnect as exc:
            log_chat_failure("Chat stream", exc)
            return
        except (asyncio.CancelledError, GeneratorExit) as exc:
            log_chat_failure("Chat stream", exc)
            raise
        except Exception as exc:
            log_chat_failure("Chat stream", exc)
            yield {"event": "error", "data": {"detail": CHAT_ERROR_MESSAGE}}
            return

        yield {
            "event": "done",
            "data": {**turn, "interrupted": False},
        }
