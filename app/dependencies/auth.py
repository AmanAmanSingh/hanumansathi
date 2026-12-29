"""FastAPI authentication dependencies for Firebase ID tokens."""
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.container import get_auth_service
from app.models.user import VerifiedContacts

firebase_bearer = HTTPBearer(scheme_name="FirebaseBearer", bearerFormat="JWT")
FirebaseCredentials = Annotated[HTTPAuthorizationCredentials, Depends(firebase_bearer)]


def get_current_user(credentials: FirebaseCredentials) -> dict:
    return get_auth_service().get_current_user(f"Bearer {credentials.credentials}")


def get_chat_user(credentials: FirebaseCredentials) -> dict:
    return get_auth_service().get_chat_user(f"Bearer {credentials.credentials}")


def get_verified_uid(credentials: FirebaseCredentials) -> str:
    return get_auth_service().get_verified_uid(f"Bearer {credentials.credentials}")


def get_current_user_with_contacts(credentials: FirebaseCredentials) -> tuple[dict, VerifiedContacts]:
    return get_auth_service().get_current_user_with_contacts(
        f"Bearer {credentials.credentials}", current_contacts=True,
    )


def login_user(credentials: FirebaseCredentials) -> dict:
    return get_auth_service().login_or_signup(f"Bearer {credentials.credentials}")
