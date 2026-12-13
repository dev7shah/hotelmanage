from functools import lru_cache

from app.ai.extractor import ExtractorProtocol, GeminiExtractor
from app.config import get_settings
from app.rate_limit import RequestRateLimiter


@lru_cache
def get_rate_limiter() -> RequestRateLimiter:
    settings = get_settings()
    return RequestRateLimiter(
        per_minute_limit=settings.rate_limit_per_minute,
        daily_ai_limit=settings.ai_daily_limit,
    )


def get_extractor() -> ExtractorProtocol:
    settings = get_settings()
    return GeminiExtractor(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        timeout_seconds=settings.llm_timeout_seconds,
    )
