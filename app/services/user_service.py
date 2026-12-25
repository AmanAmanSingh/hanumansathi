from uuid import UUID
from fastapi import HTTPException
from app.models.user import VerifiedContacts, serialize_profile
from app.repository.user_repository import UserRepository


class UserService:
    def __init__(self, repo: UserRepository):
        self.repo = repo

    def get_profile(self, user_id: UUID) -> dict | None:
        return self.repo.get_by_id(user_id)

    def update_profile(
        self, user_id: UUID, fields: dict, *, current: dict, verified: VerifiedContacts,
    ) -> dict | None:
        updates = fields.copy()
        if "full_name" in updates:
            updates["name"] = updates.pop("full_name")
        if "mobile_number" in updates:
            updates["phone"] = updates.pop("mobile_number")

        if updates.get("email") is not None:
            email = updates["email"]
            if verified.matches_email(email):
                updates["email"] = verified.email
            elif current.get("email") and email.casefold() == current["email"].casefold():
                # Existing unverified contact data remains unverified.
                del updates["email"]
            else:
                raise HTTPException(status_code=409, detail="Verify this email with Firebase and refresh your ID token first.")

        if updates.get("phone") is not None:
            phone = updates["phone"]
            if verified.matches_mobile(phone):
                updates["phone"] = verified.mobile_number
            elif phone == current.get("phone"):
                del updates["phone"]
            else:
                raise HTTPException(status_code=409, detail="Verify this mobile number with Firebase and refresh your ID token first.")

        updated = self.repo.update_profile(user_id, updates)
        return serialize_profile(updated, verified) if updated is not None else None
