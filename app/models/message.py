from typing import Any, Optional
from uuid import UUID
from pydantic import BaseModel


class Message(BaseModel):
    id: UUID
    conversation_id: UUID
    role: str
    content: str
    response_data: Optional[dict[str, Any]] = None
    metadata: dict[str, Any] = {}
    created_at: str
