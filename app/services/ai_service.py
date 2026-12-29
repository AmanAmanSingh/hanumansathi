from contextlib import aclosing
from functools import cached_property
from app.ai.contracts import PromptMetadata
from app.ai.provider import get_guidance_provider


class AIService:
    """Provider boundary for mock now and LLM/RAG orchestration later."""

    @cached_property
    def provider(self):
        return get_guidance_provider()

    def respond(self, question: str, metadata: PromptMetadata) -> dict:
        result = self.provider.respond(question, metadata)
        return {
            "answer": result.answer,
            "lesson": result.lesson,
            "scripture_reference": result.scripture_reference,
            "practices": list(result.practices),
            "follow_up_questions": list(result.follow_up_questions),
            "is_verified_scripture": result.is_verified_scripture,
        }

    async def stream(self, question: str, metadata: PromptMetadata):
        """Yields {"type": "chunk", "text": str} deltas, then a final
        {"type": "final", "data": {...}} with the same shape as respond()."""
        async with aclosing(self.provider.stream(question, metadata)) as events:
            async for event in events:
                if event.type == "final" and event.guidance is not None:
                    result = event.guidance
                    yield {
                        "type": "final",
                        "data": {
                            "answer": result.answer,
                            "lesson": result.lesson,
                            "scripture_reference": result.scripture_reference,
                            "practices": list(result.practices),
                            "follow_up_questions": list(result.follow_up_questions),
                            "is_verified_scripture": result.is_verified_scripture,
                        },
                    }
                elif event.type == "chunk" and event.text:
                    yield {"type": "chunk", "text": event.text}

    def summarize(
        self, existing_summary: str | None, messages: list[dict[str, str]],
        preferred_first_name: str | None = None,
    ) -> str:
        return self.provider.summarize(existing_summary, messages, preferred_first_name)
