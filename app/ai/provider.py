from pathlib import Path
from app.ai.contracts import Guidance, GuidanceProvider, PromptMetadata
from app.config import get_settings

PROMPT_DIR = Path(__file__).parent / "prompts"


def load_prompt(name: str) -> str:
    allowed = {"answer_guidance.md", "daily_routine.md"}
    if name not in allowed:
        raise ValueError("Unknown prompt")
    return (PROMPT_DIR / name).read_text(encoding="utf-8")


class MockGuidanceProvider(GuidanceProvider):
    def respond(self, question: str, metadata: PromptMetadata) -> Guidance:
        language = metadata.locale.lower()
        if language.startswith("hi"):
            answer = ("Aapki baat samajh raha hoon. Is paristhiti ko chhote, sambhav kadamon mein dekhiye. Hanuman Ji ki nishtha aur sahas se prerna lekar, aaj ek kaam chuniye jo aapke niyantran mein hai. Apne bharosemand vyakti se baat karna bhi sahas ka hissa hai.")
            lesson = "Sahas ka arth hai: dhairya ke saath sahi agla kadam chunna."
            practices = ("5 minute shaant saans lein.", "Apni chinta aur uske saamne ek chhota sambhav kadam likhein.")
            followups = ("Is chinta ka kaunsa hissa aaj aapke niyantran mein hai?", "Kya aap apni sthiti ke baare mein thoda aur batana chahenge?")
        else:
            answer = ("I hear what you are going through. Try breaking the situation into small, workable steps. Taking inspiration from Hanuman Ji's steadiness and courage, choose one action within your control today. Speaking with someone you trust can also be an act of courage.")
            lesson = "Courage can mean patiently choosing the next right step."
            practices = ("Take five quiet minutes for steady breathing.", "Write down the worry and one small action within your control.")
            followups = ("Which part of this feels within your control today?", "Would you like to share a little more about the situation?")
        return Guidance(answer, lesson, None, practices, followups)


def get_guidance_provider() -> GuidanceProvider:
    provider = get_settings().AI_PROVIDER.lower()
    if provider == "mock":
        return MockGuidanceProvider()
    raise RuntimeError(f"AI_PROVIDER={provider!r} is configured but no provider is installed")
