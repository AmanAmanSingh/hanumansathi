from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration, kept in one place like IntelliCare's config module."""

    APP_ENV: str = "development"
    APP_NAME: str = "Hanuman Sathi API"
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/hanumansathi"
    DB_POOL_MIN: int = 2
    DB_POOL_MAX: int = 10
    AUTO_MIGRATE: bool | None = None
    FIREBASE_SERVICE_ACCOUNT_B64: str = ""
    FIREBASE_SERVICE_ACCOUNT_JSON: str = ""
    FIREBASE_SERVICE_ACCOUNT_PATH: str = ""
    FIREBASE_PROJECT_ID: str = ""
    FIREBASE_WEB_API_KEY: str = ""
    CORS_ORIGINS: str = ""
    LOG_LEVEL: str = "INFO"
    AI_PROVIDER: str = "openai"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_MAX_TOKENS: int = 1600
    OPENAI_TIMEOUT_SECONDS: float = 30.0
    AI_INPUT_TOKEN_BUDGET: int = Field(default=6000, gt=0)
    AI_HISTORY_TOKEN_BUDGET: int = Field(default=4000, gt=0)
    OPENAI_CONTEXT_WINDOW_TOKENS: int | None = Field(default=None, gt=0)

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=True)

    @property
    def auto_migrate(self) -> bool:
        if self.AUTO_MIGRATE is not None:
            return self.AUTO_MIGRATE
        return self.APP_ENV.lower() != "production"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def model_context_window(self) -> int:
        if self.OPENAI_CONTEXT_WINDOW_TOKENS is not None:
            return self.OPENAI_CONTEXT_WINDOW_TOKENS
        if self.OPENAI_MODEL == "gpt-6-luna" or self.OPENAI_MODEL.startswith("gpt-6-luna-"):
            return 1_050_000
        if self.OPENAI_MODEL == "gpt-4o-mini" or self.OPENAI_MODEL.startswith("gpt-4o-mini-"):
            return 128_000
        # Conservative application limit for an unrecognized model; configurable above.
        return 8192


@lru_cache
def get_settings() -> Settings:
    return Settings()
