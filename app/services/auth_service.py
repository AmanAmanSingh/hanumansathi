"""Firebase token verification and local user provisioning."""
import base64
import json
import logging
import firebase_admin
from firebase_admin import auth, credentials, exceptions
from fastapi import HTTPException
from app.config import get_settings
from app.models.user import VerifiedContacts, serialize_profile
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

    @staticmethod
    def _verified_contacts(decoded: dict, *, current: bool = False) -> VerifiedContacts:
        if current:
            # Account linking and identifier changes may be newer than this ID token.
            try:
                account = auth.get_user(decoded["uid"])
            except auth.UserNotFoundError as exc:
                raise HTTPException(status_code=401, detail="Firebase account not found") from exc
            except exceptions.FirebaseError as exc:
                logger.warning("Firebase account lookup failed (%s)", type(exc).__name__)
                raise HTTPException(status_code=503, detail="Could not verify contact details with Firebase") from exc
            if account.disabled:
                raise HTTPException(status_code=403, detail="Account is disabled")
            return VerifiedContacts(
                email=account.email if account.email_verified else None,
                mobile_number=account.phone_number,
            )
        # These claims are trusted only after Firebase verifies the ID token.
        return VerifiedContacts(
            email=decoded.get("email") if decoded.get("email_verified") is True else None,
            mobile_number=decoded.get("phone_number"),
        )

    def get_current_user_with_contacts(
        self, authorization: str, *, current_contacts: bool = False,
    ) -> tuple[dict, VerifiedContacts]:
        decoded = self._verify(authorization)
        user = self.repo.get_by_firebase_uid(decoded["uid"])
        return self._require_active_user(user), self._verified_contacts(decoded, current=current_contacts)

    @staticmethod
    def _require_active_user(user: dict | None) -> dict:
        if not user:
            raise HTTPException(status_code=401, detail="User not found. Please login first.")
        if not user["is_active"]:
            raise HTTPException(status_code=403, detail="Account is disabled")
        return user

    def get_chat_user(self, authorization: str) -> dict:
        decoded = self._verify(authorization)
        return self._require_active_user(self.repo.get_chat_identity(decoded["uid"]))

    def get_verified_uid(self, authorization: str) -> str:
        return self._verify(authorization)["uid"]

    def get_current_user(self, authorization: str) -> dict:
        user, verified = self.get_current_user_with_contacts(authorization)
        return serialize_profile(user, verified)

    def login_or_signup(self, authorization: str) -> dict:
        decoded = self._verify(authorization)
        verified = self._verified_contacts(decoded, current=True)
        user = self.repo.create(
            decoded["uid"], verified.email, decoded.get("name"),
            verified.mobile_number, decoded.get("picture"),
        )
        if user is None or not user["is_active"]:
            raise HTTPException(status_code=403, detail="Account is disabled")
        return serialize_profile(user, verified)
