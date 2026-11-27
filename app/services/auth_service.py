"""Firebase token verification and local user provisioning."""
import base64
import json
import logging
from functools import lru_cache
import firebase_admin
from firebase_admin import auth, credentials
from fastapi import HTTPException
from app.config import get_settings
from app.repository.user_repository import UserRepository

logger = logging.getLogger(__name__)


class AuthService:
    def __init__(self, repo: UserRepository):
        self.repo = repo

    @staticmethod
    def _init_firebase():
        if firebase_admin._apps:
            return
        settings = get_settings()
        if settings.FIREBASE_SERVICE_ACCOUNT_B64:
            raw = base64.b64decode(settings.FIREBASE_SERVICE_ACCOUNT_B64).decode("utf-8")
            credential = credentials.Certificate(json.loads(raw))
        elif settings.FIREBASE_SERVICE_ACCOUNT_JSON:
            credential = credentials.Certificate(json.loads(settings.FIREBASE_SERVICE_ACCOUNT_JSON))
        elif settings.FIREBASE_SERVICE_ACCOUNT_PATH:
            credential = credentials.Certificate(settings.FIREBASE_SERVICE_ACCOUNT_PATH)
        else:
            credential = credentials.ApplicationDefault()
        options = {"projectId": settings.FIREBASE_PROJECT_ID} if settings.FIREBASE_PROJECT_ID else None
        firebase_admin.initialize_app(credential, options=options)

    @classmethod
    def _verify(cls, authorization: str) -> dict:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Missing Bearer token")
        try:
            cls._init_firebase()
            return auth.verify_id_token(authorization.split(" ", 1)[1], check_revoked=True)
        except HTTPException:
            raise
        except Exception as exc:
            logger.info("Firebase token rejected (%s)", type(exc).__name__)
            raise HTTPException(status_code=401, detail="Invalid or expired Firebase ID token") from exc

    def get_current_user(self, authorization: str) -> dict:
        decoded = self._verify(authorization)
        user = self.repo.get_by_firebase_uid(decoded["uid"])
        if not user:
            raise HTTPException(status_code=401, detail="User not found. Please login first.")
        if not user["is_active"]:
            raise HTTPException(status_code=403, detail="Account is disabled")
        return user

    def login_or_signup(self, authorization: str) -> dict:
        decoded = self._verify(authorization)
        user = self.repo.create(
            decoded["uid"], decoded.get("email"), decoded.get("name"),
            decoded.get("phone_number"), decoded.get("picture"),
        )
        if not user["is_active"]:
            raise HTTPException(status_code=403, detail="Account is disabled")
        return user
