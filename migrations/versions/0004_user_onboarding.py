"""Add onboarding and profile fields to users."""
from alembic import op

revision = "0004_user_onboarding"
down_revision = "0003_messages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE users
            ADD COLUMN gender VARCHAR(32),
            ADD COLUMN interests TEXT[] NOT NULL DEFAULT '{}',
            ADD COLUMN onboarding_completed BOOLEAN NOT NULL DEFAULT FALSE
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE users
            DROP COLUMN gender,
            DROP COLUMN interests,
            DROP COLUMN onboarding_completed
    """)
