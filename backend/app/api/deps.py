from functools import lru_cache

from app.ai.extractor import ExtractorProtocol
from app.ai.providers import build_extractor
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
    return build_extractor(get_settings())
