from pydantic import BaseModel, ConfigDict, Field
from app.constants.user_constants import Gender, PreferredLanguage


class UserUpdateDTO(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    name: str | None = Field(default=None, max_length=120)
    preferred_language: PreferredLanguage | None = None
    gender: Gender | None = None
    interests: list[str] | None = Field(default=None, max_length=20)
    onboarding_completed: bool | None = None
