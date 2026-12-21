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
