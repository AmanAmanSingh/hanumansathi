import json
from contextlib import aclosing
from datetime import datetime
from uuid import UUID
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from app.container import get_chat_service
from app.dependencies.auth import get_current_user
from app.dto.chat_dto import (
    ChatStreamDTO,
    ConversationCreateDTO,
    ConversationRenameDTO,
    MessageCreateDTO,
)

router = APIRouter(prefix="/chat", tags=["Chat"])


@router.post("/conversations", status_code=201)
def create_conversation(body: ConversationCreateDTO, user: dict = Depends(get_current_user)):
    data = get_chat_service().create_conversation(UUID(str(user["id"])), body.title, body.category)
    return {"message": "Conversation created", "data": data, "detail": None}


@router.get("/conversations")
def list_conversations(
    limit: int = Query(default=30, ge=1, le=100),
    before: datetime | None = None,
    user: dict = Depends(get_current_user),
):
    data = get_chat_service().list_conversations(UUID(str(user["id"])), limit, before)
    return {"message": None, "data": data, "detail": None}


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: UUID,
    limit: int | None = Query(default=None, ge=1, le=200),
    before: datetime | None = None,
    user: dict = Depends(get_current_user),
):
    data = get_chat_service().get_conversation(conversation_id, UUID(str(user["id"])), limit, before)
    return {"message": None, "data": data, "detail": None}


@router.patch("/conversations/{conversation_id}")
def rename_conversation(
    conversation_id: UUID,
    body: ConversationRenameDTO,
    user: dict = Depends(get_current_user),
):
    data = get_chat_service().rename_conversation(conversation_id, UUID(str(user["id"])), body.title)
    return {"message": "Conversation renamed", "data": data, "detail": None}


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: UUID, user: dict = Depends(get_current_user)):
    get_chat_service().delete_conversation(conversation_id, UUID(str(user["id"])))


@router.post("/conversations/{conversation_id}/messages", status_code=201)
def send_message(
    conversation_id: UUID,
    body: MessageCreateDTO,
    user: dict = Depends(get_current_user),
):
    data = get_chat_service().send_message(conversation_id, user, body)
    return {"message": "Message sent", "data": data, "detail": None}


def _sse_frame(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@router.post("/stream")
async def stream_chat(request: Request, body: ChatStreamDTO, user: dict = Depends(get_current_user)):
    """SSE endpoint: emits `conversation`, `chunk`, `done`, and `error` events.
    Conversation ownership is resolved before the stream opens so a bad
    conversation_id surfaces as a normal 404 rather than a broken SSE body."""
    service = await run_in_threadpool(get_chat_service)
    user_id = UUID(str(user["id"]))
    conversation = await run_in_threadpool(
        service.resolve_conversation, user_id, body.conversation_id, body.category
    )

    async def event_source():
        async with aclosing(service.stream_message(
            conversation, user, body.message, body.category, body.locale,
            is_disconnected=request.is_disconnected,
        )) as events:
            async for event in events:
                yield _sse_frame(event["event"], event["data"])

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
