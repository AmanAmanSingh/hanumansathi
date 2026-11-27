"""Create Firebase-backed user profiles."""
from alembic import op

revision = "0001_users"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE users (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            firebase_uid VARCHAR(128) NOT NULL UNIQUE,
            email VARCHAR(320),
            name VARCHAR(120),
            phone VARCHAR(32),
            photo_url TEXT,
            preferred_language VARCHAR(16) NOT NULL DEFAULT 'hi-Latn',
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """)
    op.execute("CREATE INDEX ix_users_firebase_uid ON users (firebase_uid)")


def downgrade() -> None:
    op.execute("DROP TABLE users")
