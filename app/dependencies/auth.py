"""FastAPI authentication dependencies for Firebase ID tokens."""
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.container import get_auth_service

firebase_bearer = HTTPBearer(scheme_name="FirebaseBearer", bearerFormat="JWT")
FirebaseCredentials = Annotated[HTTPAuthorizationCredentials, Depends(firebase_bearer)]


def get_current_user(credentials: FirebaseCredentials) -> dict:
    return get_auth_service().get_current_user(f"Bearer {credentials.credentials}")


def login_user(credentials: FirebaseCredentials) -> dict:
    return get_auth_service().login_or_signup(f"Bearer {credentials.credentials}")
