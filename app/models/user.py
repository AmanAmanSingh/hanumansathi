from datetime import date
from typing import Optional
from uuid import UUID
from pydantic import BaseModel


class User(BaseModel):
    """Pydantic domain model corresponding to a persisted user row."""
    id: UUID
    firebase_uid: str
    email: Optional[str] = None
    name: Optional[str] = None
    phone: Optional[str] = None
    photo_url: Optional[str] = None
    preferred_language: str = "hi-Latn"
    is_active: bool = True
    created_at: str
    updated_at: str
