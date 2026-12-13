from collections import defaultdict, deque
from datetime import UTC, datetime
from threading import Lock


class RequestRateLimiter:
    """Simple in-memory per-IP sliding-window limiter and daily AI call cap.

    Note: In single-process free-tier hosting, counters reset on container restart.
    """

    def __init__(self, per_minute_limit: int, daily_ai_limit: int) -> None:
        self.per_minute_limit = per_minute_limit
        self.daily_ai_limit = daily_ai_limit
        self._lock = Lock()
        self._ip_hits: dict[str, deque[float]] = defaultdict(deque)
        self._daily_date: str = ""
        self._daily_ai_calls: int = 0

    def check_ip_rate_limit(self, client_ip: str, now_ts: float | None = None) -> bool:
        now = now_ts if now_ts is not None else datetime.now(UTC).timestamp()
        cutoff = now - 60.0
        with self._lock:
            hits = self._ip_hits[client_ip]
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= self.per_minute_limit:
                return False
            hits.append(now)
            return True

    def try_consume_ai_call(self, now_dt: datetime | None = None) -> bool:
        today = (now_dt or datetime.now(UTC)).date().isoformat()
        with self._lock:
            if self._daily_date != today:
                self._daily_date = today
                self._daily_ai_calls = 0
            if self._daily_ai_calls >= self.daily_ai_limit:
                return False
            self._daily_ai_calls += 1
            return True

    def reset(self) -> None:
        with self._lock:
            self._ip_hits.clear()
            self._daily_date = ""
            self._daily_ai_calls = 0
