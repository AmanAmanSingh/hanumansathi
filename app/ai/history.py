"""Chat history limits and OpenAI token counting."""

import logging
from functools import lru_cache

import tiktoken

from app.config import get_settings

RECENT_MESSAGES = 12
SUMMARY_BATCH_SIZE = 6
MAX_HISTORY_TOKENS = 4000
MAX_SUMMARY_TOKENS = 400
MESSAGE_OVERHEAD_TOKENS = 4

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _get_encoding() -> tiktoken.Encoding:
    model = get_settings().OPENAI_MODEL
    try:
        return tiktoken.encoding_for_model(model)
    except KeyError:
        logger.warning("No tokenizer mapping for %s, using o200k_base", model)
        return tiktoken.get_encoding("o200k_base")


def count_tokens(text: str) -> int:
    return len(_get_encoding().encode_ordinary(text))


def trim_to_tokens(text: str, limit: int) -> str:
    if limit <= 0:
        return ""
    encoding = _get_encoding()
    tokens = encoding.encode_ordinary(text)
    if len(tokens) <= limit:
        return text

    # A token boundary can fall inside a UTF-8 character. Decode the complete
    # prefix and account for any change when that prefix is encoded on its own.
    end = limit
    trimmed = encoding.decode(tokens[:end], errors="ignore").rstrip()
    while len(encoding.encode_ordinary(trimmed)) > limit:
        end -= 1
        trimmed = encoding.decode(tokens[:end], errors="ignore").rstrip()
    return trimmed
