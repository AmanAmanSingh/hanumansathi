"""GuidanceProvider implementations: a mock persona for development, and an
OpenAI-backed provider that activates only when AI_PROVIDER=openai."""
import asyncio
import logging
from dataclasses import replace
from pydantic import BaseModel, ConfigDict, ValidationError
from pydantic_core import from_json
from app.Prompts import ANSWER_GUIDANCE_PROMPT, CONVERSATION_SUMMARY_PROMPT
from app.ai.contracts import Guidance, GuidanceProvider, PromptMetadata, StreamEvent, format_preferred_name
from app.ai.history import MAX_SUMMARY_TOKENS, trim_to_tokens
from app.ai.profile_tool import GET_MY_PROFILE_TOOL, ProfileToolSession
from app.config import get_settings

logger = logging.getLogger(__name__)


# Hand-verified, authentic incidents/verses used to ground mock guidance. Each
# entry cites a real, well-known episode so is_verified_scripture can be True;
# the "general" fallback has no citation and stays unverified.
_CATEGORY_CONTENT: dict[str, dict[str, dict]] = {
    "stress": {
        "en": {
            "answer": (
                "In the Valmiki Ramayana, Jambavan reminds Hanuman Ji of his strength before "
                "the leap to Lanka. One way to read that scene is as a reminder that stress "
                "can make it hard to see the strengths we still have. Think of a difficult "
                "day you got through, and choose one small step that helped then."
            ),
            "lesson": "What feels unbearable is often just forgotten strength waiting to be remembered.",
        },
        "hi": {
            "answer": (
                "Valmiki Ramayana mein, Lanka ki chhalaang se pehle Jambavan Hanuman Ji ko "
                "unki shakti yaad dilate hain. Is ghatna se ek seekh milti hai: stress mein "
                "kabhi kabhi apni kshamata dikhna mushkil ho jaata hai. Kisi aise din ko yaad "
                "kijiye jo mushkil tha aur jise aapne sambhala. Aaj usi se ek chhota kadam chuniye."
            ),
            "lesson": "Jo bojh asahya lagta hai, woh aksar bhuli hui shakti hoti hai jise yaad karna baaki hai.",
        },
        "scripture_reference": {
            "source": "Valmiki Ramayana - Kishkindha Kanda",
            "reference": "Sarga 66, where Jambavan reminds Hanuman Ji of his strength before the ocean crossing",
        },
    },
    "fear": {
        "en": {
            "answer": (
                "The Sundara Kanda recounts Hanuman Ji crossing the ocean to reach Lanka. "
                "A devotional reading is that service can give us a reason to move forward "
                "when we're afraid. Name what scares you honestly, then choose the smallest "
                "step you feel able to take."
            ),
            "lesson": "Courage isn't the absence of fear; it's devotion to the task outweighing it.",
        },
        "hi": {
            "answer": (
                "Sundara Kanda mein Hanuman Ji samudra paar karke Lanka pahunchte hain. "
                "Bhakti ki nazar se is ghatna ki ek seekh hai: seva ka bhaav dar ke beech "
                "bhi humein aage badhne ki wajah de sakta hai. Apne dar ko imandaari se "
                "pehchaniye aur ek aisa chhota kadam chuniye jo aap aaj le sakein."
            ),
            "lesson": "Sahas dar ka na hona nahi hai; yeh seva ka dar se bada ho jaana hai.",
        },
        "scripture_reference": {
            "source": "Ramayana - Sundara Kanda",
            "reference": "Sarga 1, Hanuman Ji's leap across the ocean toward Lanka",
        },
    },
    "confidence": {
        "en": {
            "answer": (
                "Before Jambavan's reminder, Hanuman Ji sat quietly among the vanaras, not "
                "volunteering, because he had forgotten his own power to leap across the "
                "ocean. The moment someone reflected his strength back to him, he rose "
                "instantly. You don't need to manufacture confidence from nothing - you "
                "likely already have proof of your own capability in your past; look for it, "
                "and let that memory be your Jambavan today."
            ),
            "lesson": "Confidence is often memory, not invention - look for proof you've already given yourself.",
        },
        "hi": {
            "answer": (
                "Jambavan ke yaad dilane se pehle, Hanuman Ji chup chaap vanaro ke beech "
                "baithe the, aage nahi aaye, kyunki woh apni samudra paar karne ki shakti "
                "bhool chuke the. Jaise hi kisi ne unki shakti unhe yaad dilayi, woh turant "
                "khade ho gaye. Aapko confidence kahin se banane ki zarurat nahi - aapke paas "
                "pehle se hi apni kshamata ka saboot hoga; use dhoondiye, aur aaj woh yaad "
                "aapka Jambavan ban jaaye."
            ),
            "lesson": "Confidence aksar yaad hai, nayi cheez nahi - apna diya hua saboot dhoondiye.",
        },
        "scripture_reference": {
            "source": "Ramayana - Kishkindha Kanda",
            "reference": "Jambavan reminding Hanuman Ji of his forgotten powers before the crossing to Lanka",
        },
    },
    "relationships": {
        "en": {
            "answer": (
                "Hanuman Ji's bond with Shri Ram was built on quiet, consistent service "
                "rather than grand declarations - he searched tirelessly for Sita Ji, carried "
                "messages with care, and stayed loyal without needing credit. Strong "
                "relationships often grow the same way: through small, steady acts of "
                "presence rather than one big gesture. Ask yourself what one small act of "
                "care you can offer someone today."
            ),
            "lesson": "Devotion is shown in small, consistent acts of service, not grand declarations.",
        },
        "hi": {
            "answer": (
                "Hanuman Ji ka Shri Ram ke saath rishta bade elaan se nahi, balki shaant aur "
                "nirantar seva se bana tha - unhone Sita Ji ko thake bina dhoonda, sandesh "
                "sambhal kar pahunchaye, aur bina kisi credit ki chaah ke wafadar rahe. "
                "Majboot rishte aksar aise hi banate hain - ek bade kaam se nahi, balki chhoti "
                "chhoti, nirantar dekhbhaal se. Aaj khud se poochiye ki aap kisi ke liye "
                "kaunsa chhota kaam kar sakte hain."
            ),
            "lesson": "Bhakti chhote, nirantar sewa ke kaamo mein dikhti hai, bade elaan mein nahi.",
        },
        "scripture_reference": {
            "source": "Ramayana - Sundara Kanda",
            "reference": "Hanuman Ji's devoted service to Shri Ram during the search for Sita Ji",
        },
    },
    "career": {
        "en": {
            "answer": (
                "The vanaras initially doubted whether anyone could cross the ocean to Lanka, "
                "until Jambavan reminded Hanuman Ji of the boons he'd forgotten he had. "
                "Sometimes the right path forward isn't about acquiring new ability - it's "
                "about recognizing strength you already carry but have stopped noticing. "
                "Before your next decision, write down one skill or past success you've been "
                "underestimating."
            ),
            "lesson": "The right next step often needs recognition of existing strength, not new ability.",
        },
        "hi": {
            "answer": (
                "Vanar pehle sanshay mein the ki Lanka tak samudra kaun paar karega, jab tak "
                "Jambavan ne Hanuman Ji ko unke bhoole hue vardaan yaad nahi dilaye. Kabhi "
                "kabhi sahi raasta nayi kshamata paane se nahi, balki us shakti ko pehchaanne "
                "se aata hai jo aapke paas pehle se hai par jis par aap dhyan dena bhool gaye "
                "hain. Apne agle faisle se pehle, ek aisi kshamata ya safalta likhiye jise aap "
                "kam aanka rahe hain."
            ),
            "lesson": "Sahi agla kadam aksar maujooda shakti ko pehchaanne se aata hai, nayi kshamata se nahi.",
        },
        "scripture_reference": {
            "source": "Ramayana - Kishkindha Kanda",
            "reference": "Jambavan reminding Hanuman Ji of his forgotten powers before the crossing to Lanka",
        },
    },
}

_GENERAL_CONTENT = {
    "en": {
        "answer": (
            "I hear what you are going through. Try breaking the situation into small, "
            "workable steps. Taking inspiration from Hanuman Ji's steadiness and courage, "
            "choose one action within your control today. Speaking with someone you trust "
            "can also be an act of courage."
        ),
        "lesson": "Courage can mean patiently choosing the next right step.",
    },
    "hi": {
        "answer": (
            "Aapki baat samajh raha hoon. Is paristhiti ko chhote, sambhav kadamon mein "
            "dekhiye. Hanuman Ji ki nishtha aur sahas se prerna lekar, aaj ek kaam chuniye jo "
            "aapke niyantran mein hai. Apne bharosemand vyakti se baat karna bhi sahas ka "
            "hissa hai."
        ),
        "lesson": "Sahas ka arth hai: dhairya ke saath sahi agla kadam chunna.",
    },
}

_PRACTICES = {
    "en": (
        "Take five quiet minutes for steady breathing.",
        "Write down the worry and one small action within your control.",
    ),
    "hi": (
        "5 minute shaant saans lein.",
        "Apni chinta aur uske saamne ek chhota sambhav kadam likhein.",
    ),
}

_FOLLOW_UPS = {
    "en": (
        "Which part of this feels within your control today?",
        "Would you like to share a little more about the situation?",
    ),
    "hi": (
        "Is chinta ka kaunsa hissa aaj aapke niyantran mein hai?",
        "Kya aap apni sthiti ke baare mein thoda aur batana chahenge?",
    ),
}


class MockGuidanceProvider(GuidanceProvider):
    """Deterministic persona responses for local development and API integration,
    with simulated chunked streaming. Category answers cite real, verifiable
    episodes (is_verified_scripture=True); the general fallback does not."""

    @staticmethod
    def _language(metadata: PromptMetadata) -> str:
        return "hi" if metadata.locale.lower().startswith("hi") else "en"

    def _build_guidance(self, metadata: PromptMetadata) -> Guidance:
        language = self._language(metadata)
        category = (metadata.category or "").lower()
        content = _CATEGORY_CONTENT.get(category)
        if content is not None:
            text = content[language]
            return Guidance(
                answer=text["answer"],
                lesson=text["lesson"],
                scripture_reference=content["scripture_reference"],
                practices=_PRACTICES[language],
                follow_up_questions=_FOLLOW_UPS[language],
                is_verified_scripture=True,
            )
        text = _GENERAL_CONTENT[language]
        return Guidance(
            answer=text["answer"],
            lesson=text["lesson"],
            scripture_reference=None,
            practices=_PRACTICES[language],
            follow_up_questions=_FOLLOW_UPS[language],
            is_verified_scripture=False,
        )

    def respond(self, question: str, metadata: PromptMetadata) -> Guidance:
        return self._build_guidance(metadata)

    async def stream(self, question: str, metadata: PromptMetadata):
        guidance = self._build_guidance(metadata)
        words = guidance.answer.split(" ")
        chunk_size = 3
        for start in range(0, len(words), chunk_size):
            piece = " ".join(words[start:start + chunk_size])
            if start + chunk_size < len(words):
                piece += " "
            yield StreamEvent(type="chunk", text=piece)
            await asyncio.sleep(0.03)
        yield StreamEvent(type="final", guidance=guidance)

    def summarize(
        self, existing_summary: str | None, messages: list[dict[str, str]],
        preferred_first_name: str | None = None,
    ) -> str:
        excerpt = "\n".join(f"{message['role']}: {message['content']}" for message in messages)
        if existing_summary:
            previous = trim_to_tokens(existing_summary, MAX_SUMMARY_TOKENS // 2)
            excerpt = f"{previous}\n{trim_to_tokens(excerpt, MAX_SUMMARY_TOKENS // 2)}"
        if preferred_first_name:
            excerpt = format_preferred_name(preferred_first_name) + "\n" + excerpt
        return trim_to_tokens(excerpt, MAX_SUMMARY_TOKENS)


class _GuidanceOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    answer: str


_GUIDANCE_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {"name": "guidance", "strict": True, "schema": _GuidanceOutput.model_json_schema()},
}
_MAX_PROFILE_TOOL_ROUNDS = 2


class OpenAIGuidanceProvider(GuidanceProvider):
    """LLM-backed provider used when AI_PROVIDER=openai. The `openai` SDK is
    imported lazily so AI_PROVIDER=mock never requires it to be installed."""

    def __init__(self):
        settings = get_settings()
        if not settings.OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY is required when AI_PROVIDER=openai")
        from openai import AsyncOpenAI, OpenAI

        timeout = settings.OPENAI_TIMEOUT_SECONDS
        self._client = OpenAI(api_key=settings.OPENAI_API_KEY, timeout=timeout)
        self._async_client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY, timeout=timeout)
        self._model = settings.OPENAI_MODEL
        self._is_luna = self._model == "gpt-6-luna" or self._model.startswith("gpt-6-luna-")
        self._reply_options = {
            "model": self._model,
            "response_format": _GUIDANCE_RESPONSE_FORMAT,
            "max_completion_tokens": settings.OPENAI_MAX_TOKENS,
        }
        if self._is_luna:
            # Luna supports function calls in Chat Completions at this effort.
            self._reply_options["extra_body"] = {"reasoning_effort": "none"}

    def _build_messages(self, question: str, metadata: PromptMetadata) -> list[dict]:
        language = (
            "Hinglish (Hindi written in Latin script)"
            if metadata.locale.lower().startswith("hi")
            else "English"
        )
        context_lines = [ANSWER_GUIDANCE_PROMPT, f"Response language: {language}"]
        if metadata.retrieved_passages:
            context_lines.append("Retrieved passages:")
            for passage in metadata.retrieved_passages:
                context_lines.append(f"- [{passage.source_title}] {passage.passage_id}")
        messages = [{"role": "system", "content": "\n".join(context_lines)}]
        if metadata.conversation_summary:
            messages.append({
                "role": "user",
                "content": f"Summary of earlier messages in this chat: {metadata.conversation_summary}",
            })
        for turn in metadata.recent_turns:
            role = "assistant" if turn["role"] == "assistant" else "user"
            messages.append({"role": role, "content": turn["content"]})
        if metadata.preferred_first_name:
            messages.append({"role": "user", "content": format_preferred_name(metadata.preferred_first_name)})
        messages.append({"role": "user", "content": question})
        return messages

    @staticmethod
    def _tool_options(metadata: PromptMetadata, allow: bool) -> dict:
        if metadata.profile_lookup is None:
            return {}
        return {
            "tools": [GET_MY_PROFILE_TOOL],
            "tool_choice": "auto" if allow else "none",
            "parallel_tool_calls": False,
        }

    @staticmethod
    def _complete_guidance(content: str, finish_reason: str | None, refusal: str) -> Guidance:
        if finish_reason != "stop":
            raise RuntimeError(f"OpenAI reply did not finish normally (finish_reason={finish_reason})")
        if refusal.strip():
            return Guidance(answer=refusal, lesson="", scripture_reference=None, practices=(), follow_up_questions=())
        try:
            output = _GuidanceOutput.model_validate_json(content)
        except ValidationError:
            raise RuntimeError("OpenAI returned invalid guidance JSON") from None
        if not output.answer.strip():
            raise RuntimeError("OpenAI returned an empty answer")
        return Guidance(
            answer=output.answer, lesson="", scripture_reference=None, practices=(), follow_up_questions=(),
        )

    def respond(self, question: str, metadata: PromptMetadata) -> Guidance:
        from openai import OpenAIError

        messages = self._build_messages(question, metadata)
        profile = ProfileToolSession(metadata.profile_lookup)
        for step in range(_MAX_PROFILE_TOOL_ROUNDS + 1):
            allow = metadata.profile_lookup is not None and step < _MAX_PROFILE_TOOL_ROUNDS
            try:
                completion = self._client.chat.completions.create(
                    messages=messages, **self._reply_options, **self._tool_options(metadata, allow),
                )
            except OpenAIError as exc:
                logger.error("OpenAI respond() failed: %s", type(exc).__name__)
                raise RuntimeError("AI guidance is temporarily unavailable") from exc
            if not completion.choices:
                raise RuntimeError("OpenAI returned no completion choices")
            choice = completion.choices[0]
            if allow and choice.finish_reason == "tool_calls" and choice.message.tool_calls:
                calls = [call.model_dump(include={"id", "type", "function"}) for call in choice.message.tool_calls]
                profile.append_results(messages, calls, choice.message.content)
                continue
            return self._complete_guidance(
                choice.message.content or "", choice.finish_reason, choice.message.refusal or "",
            )
        raise RuntimeError("OpenAI did not return a final reply")

    async def stream(self, question: str, metadata: PromptMetadata):
        from openai import OpenAIError

        messages = self._build_messages(question, metadata)
        profile = ProfileToolSession(metadata.profile_lookup)
        visible_prefix = ""
        for step in range(_MAX_PROFILE_TOOL_ROUNDS + 1):
            allow = metadata.profile_lookup is not None and step < _MAX_PROFILE_TOOL_ROUNDS
            content = ""
            refusal = ""
            sent_answer = ""
            finish_reason = None
            tool_calls: dict[int, dict] = {}
            try:
                completion_stream = await self._async_client.chat.completions.create(
                    messages=messages, stream=True, **self._reply_options, **self._tool_options(metadata, allow),
                )
                async with completion_stream:
                    async for chunk in completion_stream:
                        if not chunk.choices:
                            continue
                        choice = chunk.choices[0]
                        finish_reason = choice.finish_reason or finish_reason
                        refusal += choice.delta.refusal or ""
                        for part in choice.delta.tool_calls or ():
                            call = tool_calls.setdefault(part.index, {
                                "id": "", "type": "function", "function": {"name": "", "arguments": ""},
                            })
                            if part.id:
                                call["id"] = part.id
                            if part.function:
                                call["function"]["name"] += part.function.name or ""
                                call["function"]["arguments"] += part.function.arguments or ""
                        if not choice.delta.content:
                            continue
                        content += choice.delta.content
                        if refusal or tool_calls:
                            continue
                        try:
                            partial = from_json(content, allow_partial="trailing-strings")
                        except ValueError:
                            continue  # Full JSON is validated after the terminal chunk.
                        answer = partial.get("answer") if isinstance(partial, dict) else None
                        if isinstance(answer, str) and answer.startswith(sent_answer) and answer != sent_answer:
                            delta = answer[len(sent_answer):]
                            sent_answer = answer
                            yield StreamEvent(type="chunk", text=delta)
            except OpenAIError as exc:
                logger.error("OpenAI stream() failed: %s", type(exc).__name__)
                raise RuntimeError("AI guidance is temporarily unavailable") from exc
            if allow and finish_reason == "tool_calls" and tool_calls:
                calls = [tool_calls[index] for index in sorted(tool_calls)]
                if any(not call["id"] for call in calls):
                    raise RuntimeError("OpenAI returned an incomplete tool call")
                await asyncio.to_thread(profile.append_results, messages, calls, content or None)
                if sent_answer:
                    visible_prefix += sent_answer + "\n\n"
                    yield StreamEvent(type="chunk", text="\n\n")
                continue
            guidance = self._complete_guidance(content, finish_reason, refusal)
            if not guidance.answer.startswith(sent_answer):
                raise RuntimeError("OpenAI final answer did not match the streamed text")
            if len(guidance.answer) > len(sent_answer):
                yield StreamEvent(type="chunk", text=guidance.answer[len(sent_answer):])
            if visible_prefix:
                guidance = replace(guidance, answer=visible_prefix + guidance.answer)
            yield StreamEvent(type="final", guidance=guidance)
            return
        raise RuntimeError("OpenAI did not return a final reply")

    def summarize(
        self, existing_summary: str | None, messages: list[dict[str, str]],
        preferred_first_name: str | None = None,
    ) -> str:
        excerpt = "\n".join(f"{message['role']}: {message['content']}" for message in messages)
        context = f"Existing summary: {existing_summary or 'None'}\n\nNew excerpt:\n{excerpt}"
        if preferred_first_name:
            context += "\n\n" + format_preferred_name(preferred_first_name)
        completion = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": CONVERSATION_SUMMARY_PROMPT},
                {"role": "user", "content": context},
            ],
            max_completion_tokens=MAX_SUMMARY_TOKENS,
            extra_body={"reasoning_effort": "none"} if self._is_luna else None,
        )
        choice = completion.choices[0]
        summary = choice.message.content
        if choice.finish_reason != "stop" or not summary or not summary.strip():
            logger.warning("OpenAI summary incomplete (finish_reason=%s)", choice.finish_reason)
            raise RuntimeError("OpenAI did not return a complete conversation summary")
        summary = summary.strip()
        concern_prefix = "Original concern: "
        previous_concern = (existing_summary or "").partition("\n")[0].strip()
        concern = summary.partition("\n")[0].strip()
        if not concern.startswith(concern_prefix) or not concern.removeprefix(concern_prefix).strip():
            logger.warning("OpenAI summary missing required original concern line")
            raise RuntimeError("OpenAI summary is missing the original concern line")
        if (
            previous_concern.startswith(concern_prefix)
            and previous_concern.rstrip(".") != f"{concern_prefix}Not stated"
            and concern != previous_concern
        ):
            logger.warning("OpenAI summary did not preserve the original concern line")
            raise RuntimeError("OpenAI summary changed the original concern")
        return summary


def get_guidance_provider() -> GuidanceProvider:
    provider = get_settings().AI_PROVIDER.lower()
    if provider == "mock":
        return MockGuidanceProvider()
    if provider == "openai":
        return OpenAIGuidanceProvider()
    raise RuntimeError(f"AI_PROVIDER={provider!r} is configured but no provider is installed")
