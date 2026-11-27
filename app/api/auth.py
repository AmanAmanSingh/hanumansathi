from fastapi import APIRouter, Depends
from app.dependencies.auth import get_current_user, login_user

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post("/session", status_code=200)
def session(user=Depends(login_user)):
    return {"message": "Login successful", "data": user, "detail": None}


@router.get("/me", status_code=200)
def me(user: dict = Depends(get_current_user)):
    return {"message": None, "data": user, "detail": None}
