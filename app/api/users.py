from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from app.container import get_user_service
from app.dependencies.auth import get_current_user_with_contacts, get_verified_uid
from app.dto.user_dto import UserUpdateDTO
from app.models.user import VerifiedContacts, serialize_profile

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me")
def get_profile(identity: tuple[dict, VerifiedContacts] = Depends(get_current_user_with_contacts)):
    user, verified = identity
    return {"message": None, "data": serialize_profile(user, verified), "detail": None}


@router.patch("/me")
def update_profile(
    body: UserUpdateDTO,
    identity: tuple[dict, VerifiedContacts] = Depends(get_current_user_with_contacts),
):
    user, verified = identity
    updated = get_user_service().update_profile(
        UUID(str(user["id"])), body.model_dump(exclude_unset=True), current=user, verified=verified,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="User not found")
    return {"message": "Profile updated", "data": updated, "detail": None}


@router.delete("/me", status_code=204)
def delete_account(firebase_uid: str = Depends(get_verified_uid)):
    get_user_service().delete_account(firebase_uid)
