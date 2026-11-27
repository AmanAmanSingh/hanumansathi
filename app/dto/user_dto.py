from pydantic import BaseModel, Field


class UserUpdateDTO(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    preferred_language: str | None = Field(default=None, min_length=2, max_length=16)
