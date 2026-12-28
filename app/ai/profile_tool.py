"""Request-scoped execution of the authenticated profile tool."""
import json
import logging
from collections.abc import Callable

from app.constants.user_constants import PROFILE_FIELD_COLUMNS

logger = logging.getLogger(__name__)

GET_MY_PROFILE_TOOL = {
    "type": "function",
    "function": {
        "name": "get_my_profile",
        "description": "Read only the profile fields needed for the current user's question. Request all relevant fields together. A null result means the field is missing.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "fields": {"type": "array", "items": {"type": "string", "enum": list(PROFILE_FIELD_COLUMNS)}},
            },
            "required": ["fields"],
            "additionalProperties": False,
        },
    },
}


class ProfileToolSession:
    def __init__(self, lookup: Callable[[list[str]], dict[str, str | int | None]] | None):
        self._lookup = lookup
        self._cache: dict[str, str | int | None] = {}
        self._lookup_failed = False

    def _result(self, name: str, arguments: str) -> dict:
        try:
            args = json.loads(arguments)
            if name != "get_my_profile" or not isinstance(args, dict) or set(args) != {"fields"}:
                raise ValueError("Invalid profile tool arguments")
            fields = args["fields"]
            if (
                not isinstance(fields, list)
                or not 1 <= len(fields) <= len(PROFILE_FIELD_COLUMNS)
                or any(not isinstance(field, str) or field not in PROFILE_FIELD_COLUMNS for field in fields)
            ):
                raise ValueError("Unsupported profile fields")
        except (ValueError, TypeError):
            return {"error": "Only supported profile fields can be requested."}

        missing = [field for field in dict.fromkeys(fields) if field not in self._cache]
        if missing:
            if self._lookup is None or self._lookup_failed:
                return {"error": "Profile details are temporarily unavailable."}
            try:
                values = self._lookup(missing)
                self._cache.update({field: values.get(field) for field in missing})
                logger.info("get_my_profile retrieved fields: %s", ", ".join(missing))
            except Exception as exc:
                self._lookup_failed = True
                logger.warning("get_my_profile failed (%s)", type(exc).__name__)
                return {"error": "Profile details are temporarily unavailable."}
        return {field: self._cache[field] for field in fields}

    def append_results(self, messages: list[dict], calls: list[dict], content: str | None) -> None:
        messages.append({"role": "assistant", "content": content, "tool_calls": calls})
        for call in calls:
            function = call["function"]
            result = self._result(function["name"], function["arguments"])
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result, ensure_ascii=False)})
