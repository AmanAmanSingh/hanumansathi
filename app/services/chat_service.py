import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Lock
from uuid import UUID
from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from app.Prompts import ANSWER_GUIDANCE_PROMPT
from app.ai.contracts import PromptMetadata
from app.ai.history import (
    MAX_HISTORY_TOKENS,
    MAX_SUMMARY_TOKENS,
    MESSAGE_OVERHEAD_TOKENS,
    RECENT_MESSAGES,
    SUMMARY_BATCH_SIZE,
    count_tokens,
    trim_to_tokens,
)
from app.config import get_settings
from app.repository.chat_repository import ChatRepository
from app.services.ai_service import AIService

logger = logging.getLogger(__name__)

_summary_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="chat-summary")
_summary_jobs: set[UUID] = set()
_summary_jobs_lock = Lock()
_MAX_SUMMARY_JOBS = 32


class ChatService:
    def __init__(self, repo: ChatRepository, ai_service: AIService):
        self.repo = repo
        self.ai_service = ai_service
        # Extra framing covers language, retrieval instructions and chat roles.
        self._system_tokens = count_tokens(ANSWER_GUIDANCE_PROMPT) + 64

    def create_conversation(self, user_id: UUID, title: str | None, category: str | None) -> dict:
        return self.repo.create_conversation(user_id, title or "New conversation", category)

    def list_conversations(self, user_id: UUID, limit: int, before=None) -> list[dict]:
        return self.repo.list_conversations(user_id, limit, before)

    def get_conversation(
        self, conversation_id: UUID, user_id: UUID,
        limit: int | None = None, before: datetime | None = None,
    ) -> dict:
        conversation = self.repo.get_conversation(conversation_id, user_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        conversation["messages"] = self.repo.get_messages(conversation_id, limit, before)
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

    def _prepare_history(self, conversation_id: UUID, content: str) -> tuple[str | None, tuple[dict[str, str], ...]]:
        history = self.repo.get_prompt_history(conversation_id, MAX_HISTORY_TOKENS // MESSAGE_OVERHEAD_TOKENS)
        if history is None:
            raise HTTPException(status_code=404, detail="Conversation not found")

        budget = max(
            0, MAX_HISTORY_TOKENS - self._system_tokens
            - count_tokens(content) - get_settings().OPENAI_MAX_TOKENS,
        )
        summary = trim_to_tokens(history["summary"] or "", min(MAX_SUMMARY_TOKENS, budget))
        budget -= count_tokens(summary)

        recent = []
        for message in reversed(history["messages"]):
            cost = count_tokens(message["content"]) + MESSAGE_OVERHEAD_TOKENS
            if cost > budget:
                break
            recent.append(message)
            budget -= cost

        covered = history["summary_message_count"]
        pending = history["message_count"] - covered
        overflow = pending - len(recent)
        aged_out = max(0, pending - RECENT_MESSAGES)
        # With room in the prompt, wait until a full batch is older than the
        # recent window. Under pressure, compact earlier and keep originals in DB.
        batch_target = (max(0, aged_out - 1) // SUMMARY_BATCH_SIZE) * SUMMARY_BATCH_SIZE
        eligible = max(aged_out, overflow)
        if overflow > 0:
            batch_target = max(batch_target, overflow, min(SUMMARY_BATCH_SIZE, eligible))
        if batch_target > 0:
            self._enqueue_summary(conversation_id, covered + batch_target, covered + eligible)

        return summary or None, tuple(reversed(recent))

    def _enqueue_summary(self, conversation_id: UUID, target: int, eligible: int) -> None:
        with _summary_jobs_lock:
            if conversation_id in _summary_jobs or len(_summary_jobs) >= _MAX_SUMMARY_JOBS:
                return
            _summary_jobs.add(conversation_id)
            try:
                _summary_executor.submit(self._run_summary_job, conversation_id, target, eligible)
            except RuntimeError:
                _summary_jobs.discard(conversation_id)
                logger.warning("Could not queue summary for conversation %s", conversation_id)

    def _run_summary_job(self, conversation_id: UUID, target: int, eligible: int) -> None:
        try:
            self.summarize_history(conversation_id, target, eligible)
        except Exception as exc:
            logger.warning("Summary failed for conversation %s (%s)", conversation_id, type(exc).__name__)
        finally:
            with _summary_jobs_lock:
                _summary_jobs.discard(conversation_id)

    def summarize_history(self, conversation_id: UUID, target: int, eligible: int) -> None:
        """Process a claimed history prefix. A durable worker can call this with the same job data."""
        target = min(target, eligible)
        with self.repo.summary_session(conversation_id) as cur:
            if cur is None:
                return
            state = self.repo.get_summary_state(cur, conversation_id)
            if state is None:
                return
            summary = state["summary"]
            covered = state["summary_message_count"]
            while covered < target:
                size = min(SUMMARY_BATCH_SIZE, max(2, target - covered), eligible - covered)
                messages = self.repo.get_messages_range(cur, conversation_id, covered, size + 1)
                if len(messages) < size:
                    return
                # Prefer a complete adjacent user/assistant exchange at the boundary.
                if (
                    len(messages) > size
                    and messages[size - 1]["role"] == "user"
                    and messages[size]["role"] == "assistant"
                ):
                    if covered + size < eligible:
                        size += 1
                    elif size > 1:
                        size -= 1
                        target = covered + size

                updated = self.ai_service.summarize(summary, messages[:size])
                updated = trim_to_tokens(updated.strip(), MAX_SUMMARY_TOKENS)
                if not updated:
                    raise RuntimeError("Summary provider returned an empty result")
                if not self.repo.update_summary(cur, conversation_id, updated, covered, covered + size):
                    return
                summary = updated
                covered += size

    def send_message(self, conversation_id: UUID, user: dict, body) -> dict:
        conversation = self.repo.get_conversation(conversation_id, user["id"])
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        summary, recent = self._prepare_history(conversation_id, body.content)
        user_message = self.repo.add_message(conversation_id, "user", body.content)
        metadata = PromptMetadata(
            locale=body.locale or user.get("preferred_language", "hi-Latn"),
            category=body.category or conversation.get("category"),
            conversation_id=str(conversation_id),
            recent_turns=recent,
            conversation_summary=summary,
        )
        response_data = self._respond_safely(body.content, metadata)
        assistant_message = self.repo.add_message(
            conversation_id, "assistant", response_data["answer"], response_data,
            {"locale": metadata.locale, "category": metadata.category, "provider": get_settings().AI_PROVIDER},
        )
        title = None
        if conversation["title"] == "New conversation":
            title = body.content[:157] + ("..." if len(body.content) > 157 else "")
        self.repo.touch_conversation(conversation_id, user["id"], title)
        return {"user_message": user_message, "assistant_message": assistant_message}

    async def stream_message(
        self, conversation: dict, user: dict, content: str,
        category: str | None, locale: str | None,
        is_disconnected: Callable[[], Awaitable[bool]] | None = None,
    ) -> AsyncGenerator[dict, None]:
        """Streams the AI reply chunk by chunk, then persists the user message
        and the completed assistant message together, only once an answer
        actually exists. On failure, nothing is persisted - no orphan question
        with no reply. Yields {"event": ..., "data": ...} for the API layer to
        format as SSE frames. Never raises: AI failures are surfaced as an
        "error" event so the SSE stream stays well-formed."""
        conversation_id = conversation["id"]
        yield {
            "event": "conversation",
            "data": {"id": str(conversation_id), "title": conversation["title"]},
        }

        # Fetched before persisting the current question, so it isn't duplicated
        # below where `content` is appended as the latest turn.
        summary, recent = await run_in_threadpool(self._prepare_history, conversation_id, content)
        metadata = PromptMetadata(
            locale=locale or user.get("preferred_language", "hi-Latn"),
            category=category or conversation.get("category"),
            conversation_id=str(conversation_id),
            recent_turns=recent,
            conversation_summary=summary,
        )

        chunks: list[str] = []
        final_payload: dict | None = None
        interrupted = False
        try:
            async for event in self.ai_service.stream(content, metadata):
                if is_disconnected is not None and await is_disconnected():
                    interrupted = True
                    break
                if event["type"] == "chunk":
                    chunks.append(event["text"])
                    yield {"event": "chunk", "data": {"text": event["text"]}}
                else:
                    final_payload = event["data"]
        except Exception:
            logger.exception("AI streaming failed for conversation %s", conversation_id)
            yield {"event": "error", "data": {"detail": "AI guidance is temporarily unavailable. Please try again."}}
            return

        answer_text = (final_payload or {}).get("answer") or "".join(chunks)
        if not answer_text:
            yield {"event": "error", "data": {"detail": "AI guidance is temporarily unavailable. Please try again."}}
            return

        response_data = final_payload or {
            "answer": answer_text, "lesson": "", "scripture_reference": None,
            "practices": [], "follow_up_questions": [], "is_verified_scripture": False,
        }

        def persist_reply() -> tuple[dict, dict]:
            user_message = self.repo.add_message(conversation_id, "user", content)
            assistant_message = self.repo.add_message(
                conversation_id, "assistant", answer_text, response_data,
                {
                    "locale": metadata.locale, "category": metadata.category,
                    "provider": get_settings().AI_PROVIDER, "interrupted": interrupted,
                },
            )
            title = None
            if conversation["title"] == "New conversation":
                title = content[:157] + ("..." if len(content) > 157 else "")
            self.repo.touch_conversation(conversation_id, user["id"], title)
            return user_message, assistant_message

        user_message, assistant_message = await run_in_threadpool(persist_reply)

        yield {
            "event": "done",
            "data": {"user_message": user_message, "assistant_message": assistant_message, "interrupted": interrupted},
        }
