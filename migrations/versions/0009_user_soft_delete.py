"""Retain deleted accounts while disabling backend access."""
from alembic import op

revision = "0009_user_soft_delete"
down_revision = "0008_user_birth_details"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE users
            ADD COLUMN is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
            ADD COLUMN deleted_at TIMESTAMPTZ
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN deleted_at, DROP COLUMN is_deleted")
