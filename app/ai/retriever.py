"""Retriever implementations that ground AI guidance in scripture passages.

NullRetriever is the current default (no ingestion pipeline exists yet).
PgVectorRetriever is ready to activate once an embedding function and ingested
content exist, without any change to the AI provider or chat service.
"""
import logging
from collections.abc import Callable
from app.ai.contracts import Retriever, RetrievedPassage
from app.repository.scripture_repository import ScriptureRepository

logger = logging.getLogger(__name__)


class NullRetriever(Retriever):
    """No-op retriever used until an embedding pipeline and ingested content exist."""

    def retrieve(self, query: str, *, locale: str, limit: int = 5) -> list[RetrievedPassage]:
        return []


class PgVectorRetriever(Retriever):
    """Retrieves grounded scripture passages via pgvector nearest-neighbour search.

    Requires `scripture_passages` to be populated by a future ingestion pipeline
    and an `embed_query` function turning text into a vector; until both exist,
    this safely returns no passages so the AI provider falls back to ungrounded
    reflection instead of fabricating a citation.
    """

    def __init__(self, repo: ScriptureRepository, embed_query: Callable[[str], list[float]] | None = None):
        self._repo = repo
        self._embed_query = embed_query

    def retrieve(self, query: str, *, locale: str, limit: int = 5) -> list[RetrievedPassage]:
        if self._embed_query is None:
            return []
        try:
            embedding = self._embed_query(query)
            rows = self._repo.search_by_embedding(embedding, locale, limit)
        except Exception:
            logger.exception("Scripture retrieval failed; falling back to no passages")
            return []
        return [
            RetrievedPassage(
                passage_id=str(row["id"]),
                source_id=row["source_id"],
                source_title=row["source_title"],
                chunk_id=row["chunk_id"],
                source_version=row.get("source_version"),
            )
            for row in rows
        ]
