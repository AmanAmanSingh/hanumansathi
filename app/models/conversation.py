from typing import Optional
from uuid import UUID
from pydantic import BaseModel


class Conversation(BaseModel):
    id: UUID
    user_id: UUID
    title: str = "New conversation"
    category: Optional[str] = None
    created_at: str
    updated_at: str
