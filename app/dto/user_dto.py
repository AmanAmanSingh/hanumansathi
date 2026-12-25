import re
from datetime import date, time

from pydantic import AliasChoices, BaseModel, ConfigDict, EmailStr, Field, field_validator
from app.constants.user_constants import Gender, PreferredLanguage


class UserUpdateDTO(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    full_name: str | None = Field(default=None, max_length=120, validation_alias=AliasChoices("full_name", "name"))
    preferred_language: PreferredLanguage | None = None
    gender: Gender | None = None
    date_of_birth: date | None = None
    time_of_birth: time | None = None
    place_of_birth: str | None = Field(default=None, max_length=160)
    email: EmailStr | None = Field(default=None, max_length=320)
    mobile_number: str | None = Field(
        default=None, pattern=r"^\+[1-9][0-9]{1,14}$",
        validation_alias=AliasChoices("mobile_number", "phone"),
        description="International E.164 number, including the country code.",
    )
    interests: list[str] | None = Field(default=None, max_length=20)
    onboarding_completed: bool | None = None

    @field_validator("date_of_birth", mode="before")
    @classmethod
    def validate_birth_date(cls, value):
        if value is None:
            return None
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("Use YYYY-MM-DD for date_of_birth")
        return date.fromisoformat(value)

    @field_validator("time_of_birth", mode="before")
    @classmethod
    def validate_birth_time(cls, value):
        if value is None:
            return None
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{2}:[0-9]{2}", value):
            raise ValueError("Use HH:mm for time_of_birth")
        return time.fromisoformat(value)

    @field_validator("preferred_language", "interests", "onboarding_completed")
    @classmethod
    def validate_required_profile_values(cls, value):
        if value is None:
            raise ValueError("This field cannot be null; omit it to preserve the existing value")
        return value
