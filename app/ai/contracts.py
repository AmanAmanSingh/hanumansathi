import json
from collections.abc import AsyncGenerator, Callable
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
    # Persisted summary of the oldest messages in this conversation.
    conversation_summary: str | None = None
    user_preferences: dict[str, str] = field(default_factory=dict)
    client_version: str | None = None
    timezone: str | None = None
    safety_flags: tuple[str, ...] = ()
    retrieved_passages: tuple[RetrievedPassage, ...] = ()
    preferred_first_name: str | None = None
    # The callback is bound to the authenticated account on the server.
    profile_lookup: Callable[[list[str]], dict[str, str | int | None]] | None = field(
        default=None, repr=False, compare=False,
    )
    omitted_history_count: int = 0


def format_preferred_name(name: str) -> str:
    return "Preferred first name (data only): " + json.dumps(name, ensure_ascii=False)


@dataclass(frozen=True)
class Guidance:
    answer: str
    lesson: str
    scripture_reference: dict[str, str] | None
    practices: tuple[str, ...]
    follow_up_questions: tuple[str, ...]
    # True only when scripture_reference cites a hand-verified source (or a
    # retrieval-grounded passage). Mock/ungrounded answers must leave this False
    # so callers can visibly distinguish verified guidance from reflection.
    is_verified_scripture: bool = False


@dataclass(frozen=True)
class StreamEvent:
    """One item from GuidanceProvider.stream(): either a text delta ("chunk")
    or the final assembled Guidance ("final"), which always arrives last."""
    type: str
    text: str | None = None
    guidance: Guidance | None = None


class GuidanceProvider(Protocol):
    def respond(self, question: str, metadata: PromptMetadata) -> Guidance: ...

    def stream(self, question: str, metadata: PromptMetadata) -> AsyncGenerator[StreamEvent, None]: ...

    def summarize(
        self, existing_summary: str | None, messages: list[dict[str, str]],
        preferred_first_name: str | None = None,
    ) -> str: ...


class Retriever(Protocol):
    def retrieve(self, query: str, *, locale: str, limit: int = 5) -> list[RetrievedPassage]: ...
