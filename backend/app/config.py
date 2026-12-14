from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_postgres_url(url: str) -> str:
    """Ensure SQLAlchemy uses psycopg v3 regardless of postgres:// or postgresql:// prefix."""
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://") and "+psycopg" not in url:
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+psycopg://butler:butler_dev_password@localhost:5432/butler"
    test_database_url: str = (
        "postgresql+psycopg://butler:butler_dev_password@localhost:5432/butler_test"
    )
    hotel_timezone: str = "America/New_York"
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    reviewer_key: SecretStr = SecretStr("")
    booking_event_key: SecretStr = SecretStr("")
    demo_reset_enabled: bool = False

    ai_provider: Literal["gemini", "groq"] = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    llm_timeout_seconds: float = 10.0

    rate_limit_per_minute: int = 15
    ai_daily_limit: int = 500

    @property
    def normalized_database_url(self) -> str:
        return normalize_postgres_url(self.database_url)

    @property
    def ai_api_key(self) -> str:
        return self.groq_api_key if self.ai_provider == "groq" else self.gemini_api_key

    @property
    def ai_model(self) -> str:
        return self.groq_model if self.ai_provider == "groq" else self.gemini_model

    @property
    def normalized_test_database_url(self) -> str:
        return normalize_postgres_url(self.test_database_url)

    @property
    def allowed_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]

    @property
    def hotel_tz(self) -> ZoneInfo:
        return ZoneInfo(self.hotel_timezone)


@lru_cache
def get_settings() -> Settings:
    return Settings()
