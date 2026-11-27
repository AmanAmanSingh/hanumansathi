from pydantic import BaseModel, Field


class ConversationCreateDTO(BaseModel):
    title: str | None = Field(default=None, max_length=160)
    category: str | None = Field(default=None, max_length=64)


class MessageCreateDTO(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    category: str | None = Field(default=None, max_length=64)
    locale: str | None = Field(default=None, max_length=16)
