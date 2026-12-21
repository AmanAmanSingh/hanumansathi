from datetime import date
from typing import Optional
from uuid import UUID
from pydantic import BaseModel
from app.constants.user_constants import Gender, PreferredLanguage


class User(BaseModel):
    """Pydantic domain model corresponding to a persisted user row."""
    id: UUID
    firebase_uid: str
    email: Optional[str] = None
    name: Optional[str] = None
    phone: Optional[str] = None
    photo_url: Optional[str] = None
    preferred_language: PreferredLanguage = PreferredLanguage.HINGLISH
    gender: Optional[Gender] = None
    interests: list[str] = []
    onboarding_completed: bool = False
    is_active: bool = True
    created_at: str
    updated_at: str
