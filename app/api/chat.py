from datetime import datetime
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from app.container import get_chat_service
from app.dependencies.auth import get_current_user
from app.dto.chat_dto import ConversationCreateDTO, MessageCreateDTO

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
def get_conversation(conversation_id: UUID, user: dict = Depends(get_current_user)):
    data = get_chat_service().get_conversation(conversation_id, UUID(str(user["id"])))
    return {"message": None, "data": data, "detail": None}


@router.post("/conversations/{conversation_id}/messages", status_code=201)
def send_message(
    conversation_id: UUID,
    body: MessageCreateDTO,
    user: dict = Depends(get_current_user),
):
    data = get_chat_service().send_message(conversation_id, user, body)
    return {"message": "Message sent", "data": data, "detail": None}
