"""Add rolling conversation summary columns, used for AI context beyond the
last 12 messages (see ChatService._maintain_summary)."""
from alembic import op

revision = "0007_conversation_summary"
down_revision = "0006_scripture_passages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE conversations
            ADD COLUMN summary TEXT,
            ADD COLUMN summary_message_count INTEGER NOT NULL DEFAULT 0
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE conversations
            DROP COLUMN summary,
            DROP COLUMN summary_message_count
    """)
