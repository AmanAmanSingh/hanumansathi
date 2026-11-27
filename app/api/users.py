from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from app.container import get_user_service
from app.dependencies.auth import get_current_user
from app.dto.user_dto import UserUpdateDTO

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me")
def get_profile(user: dict = Depends(get_current_user)):
    return {"message": None, "data": user, "detail": None}


@router.patch("/me")
def update_profile(body: UserUpdateDTO, user: dict = Depends(get_current_user)):
    updated = get_user_service().update_profile(
        UUID(str(user["id"])), body.model_dump(exclude_unset=True)
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="User not found")
    return {"message": "Profile updated", "data": updated, "detail": None}
