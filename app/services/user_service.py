from uuid import UUID
from app.repository.user_repository import UserRepository


class UserService:
    def __init__(self, repo: UserRepository):
        self.repo = repo

    def get_profile(self, user_id: UUID) -> dict | None:
        return self.repo.get_by_id(user_id)

    def update_profile(self, user_id: UUID, fields: dict) -> dict | None:
        return self.repo.update_profile(user_id, fields)
