from datetime import datetime
from typing import Generic, TypeVar
from uuid import UUID
from pydantic import BaseModel, Field


class ConversationCreateDTO(BaseModel):
    title: str | None = Field(default=None, max_length=160)
    category: str | None = Field(default=None, max_length=64)


class ConversationRenameDTO(BaseModel):
    title: str = Field(min_length=1, max_length=160)


class MessageCreateDTO(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    category: str | None = Field(default=None, max_length=64)
    locale: str | None = Field(default=None, max_length=16)


class ChatStreamDTO(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: UUID | None = None
    category: str | None = Field(default=None, max_length=64)
    locale: str | None = Field(default=None, max_length=16)


# OpenAPI documentation models; existing endpoints still return their existing dictionaries.
class ScriptureReferenceDTO(BaseModel):
    title: str
    reference: str
    verse: str


class AssistantResponseDTO(BaseModel):
    answer: str
    lesson: str
    practices: list[str]
    follow_up_questions: list[str]
    scripture_reference: ScriptureReferenceDTO | None
    is_verified_scripture: bool


class ChatMessageDTO(BaseModel):
    id: UUID
    conversation_id: UUID
    role: str
    content: str
    response_data: AssistantResponseDTO | None
    metadata: dict
    created_at: datetime


class ConversationListItemDTO(BaseModel):
    id: UUID
    user_id: UUID
    title: str
    category: str | None
    created_at: datetime
    updated_at: datetime


class ConversationStateDTO(ConversationListItemDTO):
    summary: str | None
    summary_message_count: int


class ConversationDetailDTO(ConversationStateDTO):
    messages: list[ChatMessageDTO]


class ChatTurnDTO(BaseModel):
    user_message: ChatMessageDTO
    assistant_message: ChatMessageDTO


T = TypeVar("T")


class ChatResponseDTO(BaseModel, Generic[T]):
    message: str | None
    data: T
    detail: str | None
