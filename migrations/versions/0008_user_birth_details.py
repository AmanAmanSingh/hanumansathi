"""Add optional birth details to user profiles."""
from alembic import op

revision = "0008_user_birth_details"
down_revision = "0007_conversation_summary"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE users
            ADD COLUMN date_of_birth DATE,
            ADD COLUMN time_of_birth TIME WITHOUT TIME ZONE,
            ADD COLUMN place_of_birth VARCHAR(160)
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE users
            DROP COLUMN place_of_birth,
            DROP COLUMN time_of_birth,
            DROP COLUMN date_of_birth
    """)
