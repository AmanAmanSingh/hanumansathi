"""User table queries; SQL remains parameterized and isolated from services."""
from typing import Optional
from uuid import UUID
from app.constants.user_constants import PROFILE_FIELD_COLUMNS
from app.shared.db_connection import DBConnection


_USER_COLUMNS = """id, firebase_uid, email, name, phone, photo_url,
    preferred_language, gender, date_of_birth, time_of_birth, place_of_birth,
    interests, onboarding_completed, is_active, created_at, updated_at"""


class UserRepository:
    def __init__(self, conn: DBConnection):
        self._conn = conn

    def get_by_firebase_uid(self, firebase_uid: str) -> Optional[dict]:
        with self._conn.managed_cursor() as cur:
            cur.execute(
                f"SELECT {_USER_COLUMNS} FROM users WHERE firebase_uid = %s AND NOT is_deleted",
                (firebase_uid,),
            )
            return cur.fetchone()

    def get_chat_identity(self, firebase_uid: str) -> dict | None:
        with self._conn.managed_cursor() as cur:
            cur.execute(
                "SELECT id, name, preferred_language, is_active FROM users WHERE firebase_uid = %s AND NOT is_deleted",
                (firebase_uid,),
            )
            return cur.fetchone()

    def get_profile_fields(self, user_id: UUID, fields: list[str]) -> dict | None:
        if not fields or any(field not in PROFILE_FIELD_COLUMNS for field in fields):
            raise ValueError("Unsupported profile fields")
        columns = ", ".join(dict.fromkeys(PROFILE_FIELD_COLUMNS[field] for field in fields))
        with self._conn.managed_cursor() as cur:
            cur.execute(
                f"SELECT {columns} FROM users WHERE id = %s AND is_active AND NOT is_deleted",
                (str(user_id),),
            )
            return cur.fetchone()

    def get_by_id(self, user_id: UUID) -> Optional[dict]:
        with self._conn.managed_cursor() as cur:
            cur.execute(
                f"SELECT {_USER_COLUMNS} FROM users WHERE id = %s AND NOT is_deleted",
                (str(user_id),),
            )
            return cur.fetchone()

    def create(self, firebase_uid: str, email: str | None, name: str | None, phone: str | None, photo_url: str | None) -> dict | None:
        with self._conn.managed_cursor() as cur:
            cur.execute(
                f"""INSERT INTO users (firebase_uid, email, name, phone, photo_url)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (firebase_uid) DO UPDATE SET
                     email = COALESCE(EXCLUDED.email, users.email),
                     phone = COALESCE(EXCLUDED.phone, users.phone),
                     photo_url = COALESCE(EXCLUDED.photo_url, users.photo_url),
                     updated_at = NOW()
                   WHERE users.is_active AND NOT users.is_deleted
                   RETURNING {_USER_COLUMNS}""",
                (firebase_uid, email, name, phone, photo_url),
            )
            return cur.fetchone()

    def update_profile(self, user_id: UUID, fields: dict) -> Optional[dict]:
        if not fields:
            return self.get_by_id(user_id)
        allowed = {
            "name", "preferred_language", "gender", "interests", "onboarding_completed",
            "date_of_birth", "time_of_birth", "place_of_birth", "email", "phone",
        }
        if fields.keys() - allowed:
            raise ValueError("Unsupported profile field")
        assignments = ", ".join(f"{key} = %s" for key in fields)
        values = [*fields.values(), str(user_id)]
        with self._conn.managed_cursor() as cur:
            cur.execute(
                f"""UPDATE users SET {assignments}, updated_at = NOW()
                    WHERE id = %s AND is_active AND NOT is_deleted
                    RETURNING {_USER_COLUMNS}""",
                values,
            )
            return cur.fetchone()

    def soft_delete(self, firebase_uid: str) -> bool:
        with self._conn.managed_cursor() as cur:
            cur.execute(
                """UPDATE users SET is_deleted = TRUE, is_active = FALSE,
                          deleted_at = COALESCE(deleted_at, NOW()),
                          updated_at = CASE WHEN is_deleted THEN updated_at ELSE NOW() END
                   WHERE firebase_uid = %s RETURNING id""",
                (firebase_uid,),
            )
            return cur.fetchone() is not None
