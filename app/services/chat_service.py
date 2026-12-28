import json
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import aclosing
from datetime import datetime
from functools import partial
from threading import Lock
from uuid import UUID
from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from app.Prompts import ANSWER_GUIDANCE_PROMPT
from app.ai.contracts import PromptMetadata, format_preferred_name
from app.ai.history import (
    MAX_HISTORY_TOKENS,
    MAX_SUMMARY_TOKENS,
    MESSAGE_OVERHEAD_TOKENS,
    RECENT_MESSAGES,
    SUMMARY_BATCH_SIZE,
    count_tokens,
    trim_to_tokens,
)
from app.ai.profile_tool import GET_MY_PROFILE_TOOL
from app.config import get_settings
from app.repository.chat_repository import ChatRepository
from app.services.ai_service import AIService
from app.services.user_service import UserService

logger = logging.getLogger(__name__)

_summary_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="chat-summary")
_summary_jobs: dict[UUID, tuple[int, int]] = {}
_summary_jobs_lock = Lock()
_MAX_SUMMARY_JOBS = 32


def _optional_metadata(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value if value and value.casefold() != "string" else None


def _first_name(value: object) -> str | None:
    name = _optional_metadata(value)
    return name.split()[0] if name else None


def _empty_reply_details() -> dict:
    return {
        "lesson": "",
        "practices": [],
        "follow_up_questions": [],
        "scripture_reference": None,
        "is_verified_scripture": False,
    }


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
        "response_data": {**details, **_empty_reply_details(), "answer": message["content"]},
        "metadata": metadata,
    }


class ChatService:
    def __init__(self, repo: ChatRepository, ai_service: AIService, user_service: UserService):
        self.repo = repo
        self.ai_service = ai_service
        self.user_service = user_service
        # Extra framing covers language, retrieval instructions and chat roles.
        self._system_tokens = count_tokens(ANSWER_GUIDANCE_PROMPT) + 64
        if get_settings().AI_PROVIDER.lower() == "openai":
            # Reserve room for the tool definition and a small tool exchange.
            self._system_tokens += count_tokens(json.dumps(GET_MY_PROFILE_TOOL)) + 256

    def create_conversation(self, user_id: UUID, title: str | None, category: str | None) -> dict:
        return self.repo.create_conversation(
            user_id, _optional_metadata(title) or "New conversation", _optional_metadata(category),
        )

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

    def _respond_safely(self, content: str, metadata: PromptMetadata) -> dict:
        try:
            return self.ai_service.respond(content, metadata)
        except Exception as exc:
            logger.exception("AI respond() failed")
            raise HTTPException(
                status_code=503, detail="AI guidance is temporarily unavailable. Please try again."
            ) from exc

    def _prepare_history(
        self, conversation_id: UUID, content: str, profile_tokens: int = 0,
    ) -> tuple[str | None, tuple[dict[str, str], ...]]:
        history = self.repo.get_prompt_history(conversation_id, MAX_HISTORY_TOKENS // MESSAGE_OVERHEAD_TOKENS)
        if history is None:
            raise HTTPException(status_code=404, detail="Conversation not found")

        budget = max(
            0, MAX_HISTORY_TOKENS - self._system_tokens
            - count_tokens(content) - get_settings().OPENAI_MAX_TOKENS - profile_tokens,
        )
        summary = trim_to_tokens(history["summary"] or "", min(MAX_SUMMARY_TOKENS, budget))
        budget -= count_tokens(summary)

        recent = []
        for message in reversed(history["messages"]):
            cost = count_tokens(message["content"]) + MESSAGE_OVERHEAD_TOKENS
            if cost > budget:
                if recent and message["role"] == "user" and recent[-1]["role"] == "assistant":
                    recent.pop()
                break
            recent.append(message)
            budget -= cost

        covered = history["summary_message_count"]
        total = history["message_count"]
        eligible = max(0, total - RECENT_MESSAGES)
        overflow = total - covered - len(recent)
        # The incoming message is separate from this stored history. At M19,
        # 18 stored messages leave six eligible. Count from the start of the
        # thread so an early partial batch does not shift later boundaries.
        target = (eligible // SUMMARY_BATCH_SIZE) * SUMMARY_BATCH_SIZE
        if overflow > 0:
            early_target = min(eligible, covered + max(SUMMARY_BATCH_SIZE, overflow))
            target = max(target, early_target)
        if target > covered:
            self._enqueue_summary(conversation_id, target, eligible)

        return summary or None, tuple(reversed(recent))

    def _enqueue_summary(self, conversation_id: UUID, target: int, eligible: int) -> None:
        with _summary_jobs_lock:
            queued = _summary_jobs.get(conversation_id)
            if queued is not None:
                _summary_jobs[conversation_id] = (max(target, queued[0]), max(eligible, queued[1]))
                return
            if len(_summary_jobs) >= _MAX_SUMMARY_JOBS:
                return
            _summary_jobs[conversation_id] = (target, eligible)
            try:
                _summary_executor.submit(self._run_summary_job, conversation_id)
            except RuntimeError:
                del _summary_jobs[conversation_id]
                logger.warning("Could not queue summary for conversation %s", conversation_id)

    def _run_summary_job(self, conversation_id: UUID) -> None:
        while True:
            with _summary_jobs_lock:
                target, eligible = _summary_jobs[conversation_id]
            try:
                self.summarize_history(conversation_id, target, eligible)
            except Exception as exc:
                logger.warning("Summary failed for conversation %s (%s)", conversation_id, type(exc).__name__)
            with _summary_jobs_lock:
                if _summary_jobs[conversation_id] == (target, eligible):
                    del _summary_jobs[conversation_id]
                    return

    def summarize_history(self, conversation_id: UUID, target: int, eligible: int) -> None:
        """Process a claimed history prefix. A durable worker can call this with the same job data."""
        target = min(target, eligible)
        with self.repo.summary_session(conversation_id) as cur:
            state = self.repo.get_summary_state(cur, conversation_id)
            if state is None:
                return
            summary = state["summary"]
            covered = state["summary_message_count"]
            preferred_name = _first_name(state.get("user_name"))
            while covered < target:
                size = min(SUMMARY_BATCH_SIZE, target - covered)
                messages = self.repo.get_messages_range(cur, conversation_id, covered, size + 1)
                if len(messages) < size:
                    return
                # Prefer a complete adjacent user/assistant exchange at the boundary.
                if (
                    len(messages) > size
                    and messages[size - 1]["role"] == "user"
                    and messages[size]["role"] == "assistant"
                ):
                    size -= 1
                    if size == 0:
                        return  # Leave this exchange intact until more history ages out.

                updated = self.ai_service.summarize(summary, messages[:size], preferred_name)
                updated = trim_to_tokens(updated.strip(), MAX_SUMMARY_TOKENS)
                if not updated:
                    raise RuntimeError("Summary provider returned an empty result")
                if not self.repo.update_summary(cur, conversation_id, updated, covered, covered + size):
                    return
                logger.info("Summary updated for conversation %s: %s -> %s", conversation_id, covered, covered + size)
                summary = updated
                covered += size

    def _prompt_metadata(
        self, conversation: dict, user: dict, content: str,
        category: str | None, locale: str | None,
    ) -> PromptMetadata:
        preferred_name = _first_name(user.get("name"))
        profile_tokens = (
            count_tokens(format_preferred_name(preferred_name)) + MESSAGE_OVERHEAD_TOKENS if preferred_name else 0
        )
        summary, recent = self._prepare_history(conversation["id"], content, profile_tokens)
        return PromptMetadata(
            locale=_optional_metadata(locale) or _optional_metadata(user.get("preferred_language")) or "hi-Latn",
            category=_optional_metadata(category) or _optional_metadata(conversation.get("category")),
            conversation_id=str(conversation["id"]),
            recent_turns=recent,
            conversation_summary=summary,
            preferred_first_name=preferred_name,
            profile_lookup=partial(self.user_service.get_my_profile, UUID(str(user["id"]))),
        )

    def _save_reply(
        self, conversation_id: UUID, user_id: UUID, content: str,
        reply: dict, metadata: PromptMetadata, *, streamed: bool = False,
    ) -> dict:
        message_metadata: dict[str, str | bool | None] = {
            "locale": metadata.locale, "category": metadata.category, "provider": get_settings().AI_PROVIDER,
        }
        if streamed:
            message_metadata["interrupted"] = False
        title = content[:157] + ("..." if len(content) > 157 else "")
        turn = self.repo.save_turn(
            conversation_id, user_id, content, reply["answer"], _empty_reply_details(), message_metadata, title,
        )
        if turn is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return {**turn, "assistant_message": _serialize_message(turn["assistant_message"])}

    def send_message(self, conversation_id: UUID, user: dict, body) -> dict:
        conversation = self.repo.get_conversation(conversation_id, user["id"])
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        metadata = self._prompt_metadata(conversation, user, body.content, body.category, body.locale)
        reply = self._respond_safely(body.content, metadata)
        return self._save_reply(conversation_id, user["id"], body.content, reply, metadata)

    async def stream_message(
        self, conversation: dict, user: dict, content: str,
        category: str | None, locale: str | None,
        is_disconnected: Callable[[], Awaitable[bool]] | None = None,
    ) -> AsyncGenerator[dict, None]:
        """Stream answer text and commit the turn after receiving a complete reply."""
        conversation_id = conversation["id"]
        yield {
            "event": "conversation",
            "data": {"id": str(conversation_id), "title": conversation["title"]},
        }

        try:
            metadata = await run_in_threadpool(self._prompt_metadata, conversation, user, content, category, locale)
            final_payload = None
            async with aclosing(self.ai_service.stream(content, metadata)) as events:
                async for event in events:
                    if is_disconnected is not None and await is_disconnected():
                        return
                    if event["type"] == "chunk":
                        yield {"event": "chunk", "data": {"text": event["text"]}}
                    else:
                        final_payload = event["data"]
            if not final_payload or not final_payload["answer"].strip():
                raise RuntimeError("AI stream ended without a complete reply")
            turn = await run_in_threadpool(
                self._save_reply, conversation_id, user["id"], content, final_payload, metadata, streamed=True,
            )
        except Exception:
            logger.exception("Chat stream failed for conversation %s", conversation_id)
            yield {"event": "error", "data": {"detail": "Could not complete the chat reply. Please try again."}}
            return

        yield {
            "event": "done",
            "data": {**turn, "interrupted": False},
        }
