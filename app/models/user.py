from dataclasses import dataclass
from datetime import date, datetime, time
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
    date_of_birth: Optional[date] = None
    time_of_birth: Optional[time] = None
    place_of_birth: Optional[str] = None
    interests: list[str] = []
    onboarding_completed: bool = False
    is_active: bool = True
    is_deleted: bool = False
    deleted_at: datetime | None = None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class VerifiedContacts:
    email: str | None = None
    mobile_number: str | None = None

    def matches_email(self, value: str | None) -> bool:
        return bool(self.email and value and self.email.casefold() == value.casefold())

    def matches_mobile(self, value: str | None) -> bool:
        return bool(self.mobile_number and value == self.mobile_number)


def serialize_profile(user: dict, verified: VerifiedContacts) -> dict:
    """Expose profile names alongside the legacy names used by existing clients."""
    birth_date = user.get("date_of_birth")
    birth_time = user.get("time_of_birth")
    return {
        **user,
        "full_name": user.get("name"),
        "mobile_number": user.get("phone"),
        "date_of_birth": birth_date.isoformat() if birth_date is not None else None,
        "time_of_birth": birth_time.isoformat(timespec="minutes") if birth_time is not None else None,
        "email_verified": verified.matches_email(user.get("email")),
        "mobile_number_verified": verified.matches_mobile(user.get("phone")),
    }
