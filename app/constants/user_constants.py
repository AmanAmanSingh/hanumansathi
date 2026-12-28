"""Enum constraints for user profile fields."""

from enum import StrEnum


class Gender(StrEnum):
    MALE = "male"
    FEMALE = "female"
    OTHER = "other"
    PREFER_NOT_TO_SAY = "prefer_not_to_say"


class PreferredLanguage(StrEnum):
    HINDI = "hi"
    HINGLISH = "hi-Latn"
    ENGLISH = "en"


# Tool-visible fields and their fixed PostgreSQL column names.
PROFILE_FIELD_COLUMNS = {
    "full_name": "name",
    "date_of_birth": "date_of_birth",
    "age": "date_of_birth",
    "time_of_birth": "time_of_birth",
    "place_of_birth": "place_of_birth",
    "email": "email",
    "gender": "gender",
    "preferred_language": "preferred_language",
}
