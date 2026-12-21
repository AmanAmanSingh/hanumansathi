"""User table queries; SQL remains parameterized and isolated from services."""
from typing import Optional
from uuid import UUID
from app.shared.db_connection import DBConnection


class UserRepository:
    def __init__(self, conn: DBConnection):
        self._conn = conn

    def get_by_firebase_uid(self, firebase_uid: str) -> Optional[dict]:
        with self._conn.managed_cursor() as cur:
            cur.execute(
                """SELECT id, firebase_uid, email, name, phone, photo_url,
                          preferred_language, gender, interests, onboarding_completed,
                          is_active, created_at, updated_at
                   FROM users WHERE firebase_uid = %s""",
                (firebase_uid,),
            )
            return cur.fetchone()

    def get_by_id(self, user_id: UUID) -> Optional[dict]:
        with self._conn.managed_cursor() as cur:
            cur.execute(
                """SELECT id, firebase_uid, email, name, phone, photo_url,
                          preferred_language, gender, interests, onboarding_completed,
                          is_active, created_at, updated_at
                   FROM users WHERE id = %s""",
                (str(user_id),),
            )
            return cur.fetchone()

    def create(self, firebase_uid: str, email: str | None, name: str | None, phone: str | None, photo_url: str | None) -> dict:
        with self._conn.managed_cursor() as cur:
            cur.execute(
                """INSERT INTO users (firebase_uid, email, name, phone, photo_url)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (firebase_uid) DO UPDATE SET
                     email = COALESCE(EXCLUDED.email, users.email),
                     name = COALESCE(EXCLUDED.name, users.name),
                     phone = COALESCE(EXCLUDED.phone, users.phone),
                     photo_url = COALESCE(EXCLUDED.photo_url, users.photo_url),
                     updated_at = NOW()
                   RETURNING id, firebase_uid, email, name, phone, photo_url,
                             preferred_language, gender, interests, onboarding_completed,
                             is_active, created_at, updated_at""",
                (firebase_uid, email, name, phone, photo_url),
            )
            return cur.fetchone()

    def update_profile(self, user_id: UUID, fields: dict) -> Optional[dict]:
        if not fields:
            return self.get_by_id(user_id)
        allowed = {"name", "preferred_language", "gender", "interests", "onboarding_completed"}
        if fields.keys() - allowed:
            raise ValueError("Unsupported profile field")
        assignments = ", ".join(f"{key} = %s" for key in fields)
        values = [*fields.values(), str(user_id)]
        with self._conn.managed_cursor() as cur:
            cur.execute(
                f"""UPDATE users SET {assignments}, updated_at = NOW()
                    WHERE id = %s
                    RETURNING id, firebase_uid, email, name, phone, photo_url,
                              preferred_language, gender, interests, onboarding_completed,
                              is_active, created_at, updated_at""",
                values,
            )
            return cur.fetchone()
