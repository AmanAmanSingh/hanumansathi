from app.repository.home_repository import HomeRepository


class HomeService:
    def __init__(self, repo: HomeRepository):
        self.repo = repo

    def get_home_content(self) -> dict:
        return self.repo.get_home_content()

    def get_categories(self) -> list[dict]:
        return self.repo.get_categories()

    def get_suggested_questions(self, category: str | None = None) -> list[dict]:
        return self.repo.get_suggested_questions(category)
