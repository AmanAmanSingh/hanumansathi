from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class RetrievedPassage:
    passage_id: str
    source_id: str
    source_title: str
    chunk_id: str
    source_version: str | None = None


@dataclass(frozen=True)
class PromptMetadata:
    locale: str
    category: str | None = None
    conversation_id: str | None = None
    recent_turns: tuple[dict[str, str], ...] = ()
    user_preferences: dict[str, str] = field(default_factory=dict)
    client_version: str | None = None
    timezone: str | None = None
    safety_flags: tuple[str, ...] = ()
    retrieved_passages: tuple[RetrievedPassage, ...] = ()


@dataclass(frozen=True)
class Guidance:
    answer: str
    lesson: str
    scripture_reference: dict[str, str] | None
    practices: tuple[str, ...]
    follow_up_questions: tuple[str, ...]


class GuidanceProvider(Protocol):
    def respond(self, question: str, metadata: PromptMetadata) -> Guidance: ...


class Retriever(Protocol):
    def retrieve(self, query: str, *, locale: str, limit: int = 5) -> list[RetrievedPassage]: ...
