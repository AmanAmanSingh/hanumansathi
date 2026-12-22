"""Add pgvector extension and scripture_passages table for RAG retrieval.

Embeddings are stored as VECTOR(1536), matching OpenAI's text-embedding-3-small
and text-embedding-ada-002 dimensions. No ingestion pipeline exists yet; this
table is schema scaffolding for the Retriever architecture in app/ai/contracts.py.
"""
from alembic import op

revision = "0006_scripture_passages"
down_revision = "0005_user_field_constraints"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("""
        CREATE TABLE scripture_passages (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            source_id VARCHAR(128) NOT NULL,
            source_title VARCHAR(255) NOT NULL,
            source_version VARCHAR(64),
            chunk_id VARCHAR(128) NOT NULL,
            locale VARCHAR(16) NOT NULL DEFAULT 'en',
            content TEXT NOT NULL,
            embedding VECTOR(1536),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (source_id, chunk_id, locale)
        )
    """)
    op.execute(
        "CREATE INDEX ix_scripture_passages_embedding ON scripture_passages "
        "USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE scripture_passages")
