"""Home content repository boundary. Static MVP content is returned by HomeService."""
class HomeRepository:
    def get_home_content(self) -> dict:
        from app.constants.home_constants import HOME_CONTENT, HOME_CATEGORIES
        return {**HOME_CONTENT, "categories": HOME_CATEGORIES}

    def get_categories(self) -> list[dict]:
        from app.constants.home_constants import HOME_CATEGORIES
        return HOME_CATEGORIES

    def get_suggested_questions(self, category: str | None = None) -> list[dict]:
        from app.constants.home_constants import SUGGESTED_QUESTIONS
        return [
            {"category": key, "questions": questions}
            for key, questions in SUGGESTED_QUESTIONS.items()
            if category is None or key == category
        ]
