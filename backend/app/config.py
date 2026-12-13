import ipaddress
from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_postgres_url(url: str) -> str:
    """Ensure SQLAlchemy uses psycopg v3 regardless of postgres:// or postgresql:// prefix."""
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://") and "+psycopg" not in url:
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


class WhatsAppStayBinding(BaseModel):
    stay_id: str
    verified_at: AwareDatetime


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+psycopg://butler:butler_dev_password@localhost:5432/butler"
    test_database_url: str = (
        "postgresql+psycopg://butler:butler_dev_password@localhost:5432/butler_test"
    )
    hotel_timezone: str = "America/New_York"
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    guest_session_secret: str = ""
    guest_demo_enabled: bool = False
    guest_demo_room: str = "101"
    legacy_web_requests_enabled: bool = False
    whatsapp_enabled: bool = False
    whatsapp_app_secret: SecretStr = SecretStr("")
    whatsapp_verify_token: SecretStr = SecretStr("")
    whatsapp_access_token: SecretStr = SecretStr("")
    whatsapp_phone_number_id: str = ""
    whatsapp_graph_version: str = ""
    whatsapp_stay_bindings: dict[str, WhatsAppStayBinding] = {}

    ai_provider: Literal["gemini", "groq"] = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    llm_timeout_seconds: float = 10.0

    rate_limit_per_minute: int = 15
    ai_daily_limit: int = 500
    trust_proxy_headers: bool = False
    trusted_proxy_cidrs: str = (
        "127.0.0.1/32,::1/128,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10"
    )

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
    def trusted_proxy_networks(
        self,
    ) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
        networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
        for raw in self.trusted_proxy_cidrs.split(","):
            entry = raw.strip()
            if entry:
                networks.append(ipaddress.ip_network(entry, strict=False))
        return tuple(networks)

    @property
    def hotel_tz(self) -> ZoneInfo:
        return ZoneInfo(self.hotel_timezone)


@lru_cache
def get_settings() -> Settings:
    return Settings()
