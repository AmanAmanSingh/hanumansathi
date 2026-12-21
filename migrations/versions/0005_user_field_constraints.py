"""Constrain gender and preferred_language to known values."""
from alembic import op

revision = "0005_user_field_constraints"
down_revision = "0004_user_onboarding"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        UPDATE users SET preferred_language = 'hi-Latn'
        WHERE preferred_language NOT IN ('hi-Latn', 'en')
    """)
    op.execute("""
        ALTER TABLE users
            ADD CONSTRAINT ck_users_preferred_language CHECK (preferred_language IN ('hi-Latn', 'en')),
            ADD CONSTRAINT ck_users_gender CHECK (gender IS NULL OR gender IN ('male', 'female', 'other', 'prefer_not_to_say'))
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE users
            DROP CONSTRAINT ck_users_preferred_language,
            DROP CONSTRAINT ck_users_gender
    """)
