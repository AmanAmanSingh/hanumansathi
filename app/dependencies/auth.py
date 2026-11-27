"""FastAPI authentication dependencies for Firebase ID tokens."""
from fastapi import Header
from app.container import get_auth_service


def get_current_user(authorization: str = Header(...)) -> dict:
    return get_auth_service().get_current_user(authorization)


def login_user(authorization: str = Header(...)) -> dict:
    return get_auth_service().login_or_signup(authorization)
