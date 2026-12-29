"""SQL repository for conversations and chat messages."""
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Optional
from uuid import UUID
from psycopg import Cursor, connect
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.config import get_settings
from app.shared.db_connection import DBConnection


class ChatRepository:
    def __init__(self, conn: DBConnection):
        self._conn = conn

    def create_conversation(self, user_id: UUID, title: str, category: str | None) -> dict | None:
        with self._conn.managed_cursor() as cur:
            cur.execute("SELECT id FROM users WHERE id = %s AND is_active AND NOT is_deleted FOR SHARE", (str(user_id),))
            if cur.fetchone() is None:
                return None
            cur.execute(
                """INSERT INTO conversations (user_id, title, category)
                   VALUES (%s, %s, %s)
                   RETURNING id, user_id, title, category, summary, summary_message_count,
                             created_at, updated_at""",
                (str(user_id), title, category),
            )
            return cur.fetchone()

    def list_conversations(self, user_id: UUID, limit: int, before: datetime | None = None) -> list[dict]:
        with self._conn.managed_cursor() as cur:
            if before:
                cur.execute(
                    """SELECT id, user_id, title, category, created_at, updated_at
                       FROM conversations WHERE user_id = %s AND updated_at < %s
                         AND (title <> 'New conversation' OR EXISTS (
                             SELECT 1 FROM messages WHERE conversation_id = conversations.id))
                       ORDER BY updated_at DESC LIMIT %s""",
                    (str(user_id), before, limit),
                )
            else:
                cur.execute(
                    """SELECT id, user_id, title, category, created_at, updated_at
                       FROM conversations WHERE user_id = %s
                         AND (title <> 'New conversation' OR EXISTS (
                             SELECT 1 FROM messages WHERE conversation_id = conversations.id))
                       ORDER BY updated_at DESC LIMIT %s""",
                    (str(user_id), limit),
                )
            return cur.fetchall()

    def get_conversation(self, conversation_id: UUID, user_id: UUID) -> Optional[dict]:
        with self._conn.managed_cursor() as cur:
            cur.execute(
                """SELECT id, user_id, title, category, summary, summary_message_count,
                          created_at, updated_at
                   FROM conversations WHERE id = %s AND user_id = %s""",
                (str(conversation_id), str(user_id)),
            )
            return cur.fetchone()

    def get_messages(self, conversation_id: UUID, limit: int | None = None, before: datetime | None = None) -> list[dict]:
        with self._conn.managed_cursor() as cur:
            if limit:
                if before:
                    cur.execute(
                        """SELECT id, conversation_id, role, content, response_data,
                                  metadata, created_at FROM messages
                           WHERE conversation_id = %s AND created_at < %s
                           ORDER BY created_at DESC, id DESC LIMIT %s""",
                        (str(conversation_id), before, limit),
                    )
                else:
                    cur.execute(
                        """SELECT id, conversation_id, role, content, response_data,
                                  metadata, created_at FROM messages
                           WHERE conversation_id = %s ORDER BY created_at DESC, id DESC LIMIT %s""",
                        (str(conversation_id), limit),
                    )
                return list(reversed(cur.fetchall()))
            cur.execute(
                """SELECT id, conversation_id, role, content, response_data,
                          metadata, created_at FROM messages
                   WHERE conversation_id = %s ORDER BY created_at, id""",
                (str(conversation_id),),
            )
            return cur.fetchall()

    def save_turn(
        self, conversation_id: UUID, user_id: UUID, content: str,
        assistant_content: str, response_data: dict, metadata: dict, auto_title: str,
        *, before_commit: Callable[[], None] | None = None,
    ) -> dict | None:
        with self._conn.managed_cursor() as cur:
            cur.execute("SELECT id FROM users WHERE id = %s AND is_active AND NOT is_deleted FOR SHARE", (str(user_id),))
            if cur.fetchone() is None:
                return None
            # Serialize appends so the summary count refers to a stable prefix.
            cur.execute(
                "SELECT title FROM conversations WHERE id = %s AND user_id = %s FOR NO KEY UPDATE",
                (str(conversation_id), str(user_id)),
            )
            conversation = cur.fetchone()
            if conversation is None:
                return None
            user_message = self._insert_message(cur, conversation_id, "user", content)
            assistant_message = self._insert_message(
                cur, conversation_id, "assistant", assistant_content, response_data, metadata,
            )
            cur.execute(
                "UPDATE conversations SET title = %s, updated_at = clock_timestamp() WHERE id = %s",
                (auto_title if conversation["title"] == "New conversation" else conversation["title"],
                 str(conversation_id)),
            )
            if before_commit is not None:
                before_commit()  # Any exception rolls back the entire turn.
            return {"user_message": user_message, "assistant_message": assistant_message}

    @staticmethod
    def _insert_message(
        cur: Cursor, conversation_id: UUID, role: str, content: str,
        response_data: dict | None = None, metadata: dict | None = None,
    ) -> dict:
        cur.execute(
            """INSERT INTO messages (conversation_id, role, content, response_data, metadata, created_at)
               VALUES (%s, %s, %s, %s, %s, GREATEST(clock_timestamp(), (
                   SELECT MAX(created_at) + INTERVAL '1 microsecond'
                   FROM messages WHERE conversation_id = %s
               )))
               RETURNING id, conversation_id, role, content, response_data, metadata, created_at""",
            (str(conversation_id), role, content,
             Jsonb(response_data) if response_data is not None else None,
             Jsonb(metadata or {}), str(conversation_id)),
        )
        return cur.fetchone()

    def get_prompt_history(self, conversation_id: UUID, limit: int) -> dict | None:
        """Read the summary and latest unsummarized messages in one snapshot."""
        with self._conn.managed_cursor() as cur:
            cur.execute(
                """WITH history AS (
                       SELECT id, summary, summary_message_count,
                              (SELECT COUNT(*) FROM messages WHERE conversation_id = c.id) AS message_count
                       FROM conversations c WHERE c.id = %s
                   )
                   SELECT summary, summary_message_count, message_count,
                          COALESCE((SELECT jsonb_agg(
                              jsonb_build_object('role', recent.role, 'content', recent.content)
                              ORDER BY recent.created_at, recent.id
                          ) FROM (
                              SELECT id, created_at, role, content FROM messages
                              WHERE conversation_id = history.id
                              ORDER BY created_at DESC, id DESC
                              LIMIT LEAST(%s, GREATEST(history.message_count - history.summary_message_count, 0))
                          ) AS recent), '[]'::jsonb) AS messages
                   FROM history""",
                (str(conversation_id), limit),
            )
            return cur.fetchone()

    @contextmanager
    def summary_session(self, conversation_id: UUID) -> Iterator[Cursor]:
        """Serialize summary workers without holding a database transaction."""
        with connect(
            get_settings().DATABASE_URL, connect_timeout=5, autocommit=True, row_factory=dict_row
        ) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT pg_advisory_lock(hashtextextended(%s, 0))",
                (f"chat-summary:{conversation_id}",),
            )
            yield cur

    def get_summary_state(self, cur: Cursor, conversation_id: UUID) -> dict | None:
        cur.execute(
            """SELECT c.summary, c.summary_message_count, u.name AS user_name
               FROM conversations c JOIN users u ON u.id = c.user_id
               WHERE c.id = %s AND u.is_active AND NOT u.is_deleted""",
            (str(conversation_id),),
        )
        return cur.fetchone()

    def get_messages_range(self, cur: Cursor, conversation_id: UUID, offset: int, limit: int) -> list[dict]:
        cur.execute(
            """SELECT role, content FROM messages WHERE conversation_id = %s
               ORDER BY created_at, id LIMIT %s OFFSET %s""",
            (str(conversation_id), limit, offset),
        )
        return cur.fetchall()

    def update_summary(
        self, cur: Cursor, conversation_id: UUID, summary: str, previous_count: int, new_count: int,
    ) -> bool:
        cur.execute(
            """UPDATE conversations SET summary = %s, summary_message_count = %s
               WHERE id = %s AND summary_message_count = %s
                 AND EXISTS (SELECT 1 FROM users WHERE id = conversations.user_id AND is_active AND NOT is_deleted)""",
            (summary, new_count, str(conversation_id), previous_count),
        )
        return cur.rowcount == 1

    def rename_conversation(self, conversation_id: UUID, user_id: UUID, title: str) -> Optional[dict]:
        with self._conn.managed_cursor() as cur:
            cur.execute(
                """UPDATE conversations SET title = %s, updated_at = NOW()
                   WHERE id = %s AND user_id = %s
                   RETURNING id, user_id, title, category, created_at, updated_at""",
                (title, str(conversation_id), str(user_id)),
            )
            return cur.fetchone()

    def delete_conversation(self, conversation_id: UUID, user_id: UUID) -> bool:
        """Deletes the conversation and, via ON DELETE CASCADE, its messages.
        Returns True if a row was deleted."""
        with self._conn.managed_cursor() as cur:
            cur.execute(
                "DELETE FROM conversations WHERE id = %s AND user_id = %s",
                (str(conversation_id), str(user_id)),
            )
            return cur.rowcount > 0
