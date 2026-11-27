"""SQL repository for conversations and chat messages."""
from datetime import datetime
from typing import Optional
from uuid import UUID
from psycopg.types.json import Jsonb
from app.shared.db_connection import DBConnection


class ChatRepository:
    def __init__(self, conn: DBConnection):
        self._conn = conn

    def create_conversation(self, user_id: UUID, title: str, category: str | None) -> dict:
        with self._conn.managed_cursor() as cur:
            cur.execute(
                """INSERT INTO conversations (user_id, title, category)
                   VALUES (%s, %s, %s)
                   RETURNING id, user_id, title, category, created_at, updated_at""",
                (str(user_id), title, category),
            )
            return cur.fetchone()

    def list_conversations(self, user_id: UUID, limit: int, before: datetime | None = None) -> list[dict]:
        with self._conn.managed_cursor() as cur:
            if before:
                cur.execute(
                    """SELECT id, user_id, title, category, created_at, updated_at
                       FROM conversations WHERE user_id = %s AND updated_at < %s
                       ORDER BY updated_at DESC LIMIT %s""",
                    (str(user_id), before, limit),
                )
            else:
                cur.execute(
                    """SELECT id, user_id, title, category, created_at, updated_at
                       FROM conversations WHERE user_id = %s
                       ORDER BY updated_at DESC LIMIT %s""",
                    (str(user_id), limit),
                )
            return cur.fetchall()

    def get_conversation(self, conversation_id: UUID, user_id: UUID) -> Optional[dict]:
        with self._conn.managed_cursor() as cur:
            cur.execute(
                """SELECT id, user_id, title, category, created_at, updated_at
                   FROM conversations WHERE id = %s AND user_id = %s""",
                (str(conversation_id), str(user_id)),
            )
            return cur.fetchone()

    def get_messages(self, conversation_id: UUID, limit: int | None = None) -> list[dict]:
        with self._conn.managed_cursor() as cur:
            if limit:
                cur.execute(
                    """SELECT id, conversation_id, role, content, response_data,
                              metadata, created_at FROM messages
                       WHERE conversation_id = %s ORDER BY created_at DESC LIMIT %s""",
                    (str(conversation_id), limit),
                )
                return list(reversed(cur.fetchall()))
            cur.execute(
                """SELECT id, conversation_id, role, content, response_data,
                          metadata, created_at FROM messages
                   WHERE conversation_id = %s ORDER BY created_at""",
                (str(conversation_id),),
            )
            return cur.fetchall()

    def add_message(self, conversation_id: UUID, role: str, content: str,
                    response_data: dict | None = None, metadata: dict | None = None) -> dict:
        with self._conn.managed_cursor() as cur:
            cur.execute(
                """INSERT INTO messages (conversation_id, role, content, response_data, metadata)
                   VALUES (%s, %s, %s, %s, %s)
                   RETURNING id, conversation_id, role, content, response_data, metadata, created_at""",
                (str(conversation_id), role, content,
                 Jsonb(response_data) if response_data is not None else None,
                 Jsonb(metadata or {})),
            )
            return cur.fetchone()

    def touch_conversation(self, conversation_id: UUID, user_id: UUID, title: str | None = None) -> None:
        with self._conn.managed_cursor() as cur:
            cur.execute(
                """UPDATE conversations SET title = COALESCE(%s, title), updated_at = NOW()
                   WHERE id = %s AND user_id = %s""",
                (title, str(conversation_id), str(user_id)),
            )
