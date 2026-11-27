from app.ai.contracts import PromptMetadata
from app.ai.provider import get_guidance_provider


class AIService:
    """Provider boundary for mock now and LLM/RAG orchestration later."""

    def __init__(self):
        self.provider = get_guidance_provider()

    def respond(self, question: str, metadata: PromptMetadata) -> dict:
        result = self.provider.respond(question, metadata)
        return {
            "answer": result.answer,
            "lesson": result.lesson,
            "scripture_reference": result.scripture_reference,
            "practices": list(result.practices),
            "follow_up_questions": list(result.follow_up_questions),
        }
