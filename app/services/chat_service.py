from uuid import UUID
from fastapi import HTTPException
from app.ai.contracts import PromptMetadata
from app.ai.provider import get_guidance_provider
from app.repository.chat_repository import ChatRepository
from app.services.ai_service import AIService


class ChatService:
    def __init__(self, repo: ChatRepository, ai_service: AIService):
        self.repo = repo
        self.ai_service = ai_service

    def create_conversation(self, user_id: UUID, title: str | None, category: str | None) -> dict:
        return self.repo.create_conversation(user_id, title or "New conversation", category)

    def list_conversations(self, user_id: UUID, limit: int, before=None) -> list[dict]:
        return self.repo.list_conversations(user_id, limit, before)

    def get_conversation(self, conversation_id: UUID, user_id: UUID) -> dict:
        conversation = self.repo.get_conversation(conversation_id, user_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        conversation["messages"] = self.repo.get_messages(conversation_id)
        return conversation

    def send_message(self, conversation_id: UUID, user: dict, body) -> dict:
        conversation = self.repo.get_conversation(conversation_id, user["id"])
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        user_message = self.repo.add_message(conversation_id, "user", body.content)
        recent = self.repo.get_messages(conversation_id, limit=12)
        metadata = PromptMetadata(
            locale=body.locale or user.get("preferred_language", "hi-Latn"),
            category=body.category or conversation.get("category"),
            conversation_id=str(conversation_id),
            recent_turns=tuple({"role": msg["role"], "content": msg["content"]} for msg in recent),
        )
        response_data = self.ai_service.respond(body.content, metadata)
        assistant_message = self.repo.add_message(
            conversation_id, "assistant", response_data["answer"], response_data,
            {"locale": metadata.locale, "category": metadata.category, "provider": "mock"},
        )
        title = None
        if conversation["title"] == "New conversation":
            title = body.content[:157] + ("..." if len(body.content) > 157 else "")
        self.repo.touch_conversation(conversation_id, user["id"], title)
        return {"user_message": user_message, "assistant_message": assistant_message}
