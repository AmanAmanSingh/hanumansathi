import asyncio
import json
from contextlib import aclosing
from datetime import datetime
from time import perf_counter
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from app.container import get_chat_service
from app.dependencies.auth import get_chat_user
from app.dto.chat_dto import (
    ChatResponseDTO,
    ChatStreamDTO,
    ChatTurnDTO,
    ConversationCreateDTO,
    ConversationDetailDTO,
    ConversationListItemDTO,
    ConversationRenameDTO,
    ConversationStateDTO,
    MessageCreateDTO,
)
from app.services.chat_service import CHAT_ERROR_MESSAGE, log_chat_failure
from app.shared.request_logging import log_chat_result

router = APIRouter(prefix="/chat", tags=["Chat"])


async def _wait_for_disconnect(request: Request) -> None:
    while (await request.receive())["type"] != "http.disconnect":
        continue


@router.post("/conversations", status_code=201, responses={201: {"model": ChatResponseDTO[ConversationStateDTO]}})
def create_conversation(body: ConversationCreateDTO, user: dict = Depends(get_chat_user)):
    data = get_chat_service().create_conversation(UUID(str(user["id"])), body.title, body.category)
    return {"message": "Conversation created", "data": data, "detail": None}


@router.get("/conversations", responses={200: {"model": ChatResponseDTO[list[ConversationListItemDTO]]}})
def list_conversations(
    limit: int = Query(default=30, ge=1, le=100),
    before: datetime | None = None,
    user: dict = Depends(get_chat_user),
):
    data = get_chat_service().list_conversations(UUID(str(user["id"])), limit, before)
    return {"message": None, "data": data, "detail": None}


@router.get("/conversations/{conversation_id}", responses={200: {"model": ChatResponseDTO[ConversationDetailDTO]}})
def get_conversation(
    conversation_id: UUID,
    limit: int | None = Query(default=None, ge=1, le=200),
    before: datetime | None = None,
    user: dict = Depends(get_chat_user),
):
    data = get_chat_service().get_conversation(conversation_id, UUID(str(user["id"])), limit, before)
    return {"message": None, "data": data, "detail": None}


@router.patch("/conversations/{conversation_id}", responses={200: {"model": ChatResponseDTO[ConversationListItemDTO]}})
def rename_conversation(
    conversation_id: UUID,
    body: ConversationRenameDTO,
    user: dict = Depends(get_chat_user),
):
    data = get_chat_service().rename_conversation(conversation_id, UUID(str(user["id"])), body.title)
    return {"message": "Conversation renamed", "data": data, "detail": None}


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: UUID, user: dict = Depends(get_chat_user)):
    get_chat_service().delete_conversation(conversation_id, UUID(str(user["id"])))


@router.post("/conversations/{conversation_id}/messages", status_code=201, responses={201: {"model": ChatResponseDTO[ChatTurnDTO]}})
async def send_message(
    request: Request,
    conversation_id: UUID,
    body: MessageCreateDTO,
    user: dict = Depends(get_chat_user),
):
    start_time = getattr(request.state, "request_started_at", perf_counter())
    outcome = "failed"
    disconnect_task = asyncio.create_task(_wait_for_disconnect(request))

    async def is_disconnected() -> bool:
        return disconnect_task.done()

    try:
        service = await run_in_threadpool(get_chat_service)
        data = await run_in_threadpool(
            service.send_message, conversation_id, user, body, is_disconnected=is_disconnected,
        )
        outcome = "success"
    except HTTPException as exc:
        if exc.status_code == 499:
            outcome = "disconnected"
        raise
    except asyncio.CancelledError as exc:
        outcome = "disconnected"
        log_chat_failure("Chat request", exc)
        raise
    except Exception as exc:
        log_chat_failure("Chat request", exc)
        raise HTTPException(status_code=503, detail=CHAT_ERROR_MESSAGE) from None
    finally:
        log_chat_result(start_time, outcome, streamed=False)
        disconnect_task.cancel()
        await asyncio.gather(disconnect_task, return_exceptions=True)
    return {"message": "Message sent", "data": data, "detail": None}


def _sse_frame(event: str, data: dict) -> str:
    payload = json.dumps(data, default=lambda value: value.isoformat() if isinstance(value, datetime) else str(value))
    return f"event: {event}\ndata: {payload}\n\n"


@router.post("/stream", response_class=StreamingResponse, responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}, "description": "SSE conversation, chunk, done or error events"}})
async def stream_chat(request: Request, body: ChatStreamDTO, user: dict = Depends(get_chat_user)):
    """SSE endpoint: emits `conversation`, `chunk`, `done`, and `error` events.
    Conversation ownership is resolved before the stream opens so a bad
    conversation_id surfaces as a normal 404 rather than a broken SSE body."""
    start_time = getattr(request.state, "request_started_at", perf_counter())
    try:
        service = await run_in_threadpool(get_chat_service)
        user_id = UUID(str(user["id"]))
        conversation = await run_in_threadpool(
            service.resolve_conversation, user_id, body.conversation_id, body.category
        )
    except HTTPException:
        log_chat_result(start_time, "failed", streamed=True)
        raise
    except Exception as exc:
        log_chat_failure("Chat stream setup", exc)

        async def event_source():
            try:
                yield _sse_frame("error", {"detail": CHAT_ERROR_MESSAGE})
            finally:
                log_chat_result(start_time, "failed", streamed=True)
    else:
        async def event_source():
            outcome = "disconnected"
            # Older ASGI versions already have a disconnect listener in StreamingResponse.
            spec = tuple(map(int, request.scope.get("asgi", {}).get("spec_version", "2.0").split(".")))
            disconnect_task = asyncio.create_task(_wait_for_disconnect(request)) if spec >= (2, 4) else None

            async def is_disconnected() -> bool:
                if disconnect_task is not None:
                    return disconnect_task.done()
                return await request.is_disconnected()

            try:
                async with aclosing(service.stream_message(
                    conversation, user, body.message, body.category, body.locale,
                    is_disconnected=is_disconnected,
                )) as events:
                    async for event in events:
                        if event["event"] == "done":
                            outcome = "success"
                        elif event["event"] == "error":
                            outcome = "failed"
                        yield _sse_frame(event["event"], event["data"])
            except Exception:
                outcome = "failed"
                raise
            finally:
                log_chat_result(start_time, outcome, streamed=True)
                if disconnect_task is not None:
                    disconnect_task.cancel()
                    await asyncio.gather(disconnect_task, return_exceptions=True)

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
