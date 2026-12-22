"""Repository for ingested scripture passages used by RAG retrieval.

No ingestion pipeline exists yet; these methods exist so a future embedding
job and Retriever implementation have a working, correctly-typed data layer
to build on.
"""
from typing import Optional
from app.shared.db_connection import DBConnection


def to_vector_literal(embedding: list[float]) -> str:
    """Formats a Python float list as a pgvector text literal, e.g. "[0.1,0.2]"."""
    return "[" + ",".join(repr(float(value)) for value in embedding) + "]"


class ScriptureRepository:
    def __init__(self, conn: DBConnection):
        self._conn = conn

    def search_by_embedding(self, embedding: list[float], locale: str, limit: int = 5) -> list[dict]:
        """Nearest-neighbour search over pgvector embeddings, filtered by locale."""
        vector_literal = to_vector_literal(embedding)
        with self._conn.managed_cursor() as cur:
            cur.execute(
                """SELECT id, source_id, source_title, source_version, chunk_id, content,
                          1 - (embedding <=> %s::vector) AS similarity
                   FROM scripture_passages
                   WHERE locale = %s AND embedding IS NOT NULL
                   ORDER BY embedding <=> %s::vector
                   LIMIT %s""",
                (vector_literal, locale, vector_literal, limit),
            )
            return cur.fetchall()

    def upsert_passage(
        self, source_id: str, source_title: str, chunk_id: str, content: str,
        embedding: list[float], locale: str = "en", source_version: Optional[str] = None,
    ) -> dict:
        """Inserts or refreshes a single ingested passage. Used by a future
        ingestion pipeline; not yet called by any live request path."""
        vector_literal = to_vector_literal(embedding)
        with self._conn.managed_cursor() as cur:
            cur.execute(
                """INSERT INTO scripture_passages
                       (source_id, source_title, source_version, chunk_id, locale, content, embedding)
                   VALUES (%s, %s, %s, %s, %s, %s, %s::vector)
                   ON CONFLICT (source_id, chunk_id, locale) DO UPDATE SET
                       source_title = EXCLUDED.source_title,
                       source_version = EXCLUDED.source_version,
                       content = EXCLUDED.content,
                       embedding = EXCLUDED.embedding
                   RETURNING id, source_id, source_title, source_version, chunk_id, locale, content, created_at""",
                (source_id, source_title, source_version, chunk_id, locale, content, vector_literal),
            )
            return cur.fetchone()
