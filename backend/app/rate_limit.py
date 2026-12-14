from collections import OrderedDict, deque
from datetime import UTC, datetime
from threading import Lock
from time import monotonic

MAX_ACTIVE_CLIENTS = 256


class RequestRateLimiter:
    """Simple in-memory per-IP sliding-window limiter and daily AI call cap.

    Note: In single-process free-tier hosting, counters reset on container restart.
    """

    def __init__(self, per_minute_limit: int, daily_ai_limit: int) -> None:
        self.per_minute_limit = per_minute_limit
        self.daily_ai_limit = daily_ai_limit
        self._lock = Lock()
        self._ip_hits: OrderedDict[str, deque[float]] = OrderedDict()
        self._daily_date: str = ""
        self._daily_ai_calls: int = 0

    def check_ip_rate_limit(self, client_ip: str, now_ts: float | None = None) -> bool:
        with self._lock:
            now = now_ts if now_ts is not None else monotonic()
            cutoff = now - 60.0
            while self._ip_hits and next(iter(self._ip_hits.values()))[-1] <= cutoff:
                self._ip_hits.popitem(last=False)

            hits = self._ip_hits.get(client_ip)
            if hits is None:
                if self.per_minute_limit <= 0 or len(self._ip_hits) >= MAX_ACTIVE_CLIENTS:
                    return False
                hits = self._ip_hits[client_ip] = deque()
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= self.per_minute_limit:
                return False
            hits.append(now)
            self._ip_hits.move_to_end(client_ip)
            return True

    def try_consume_ai_call(self, now_dt: datetime | None = None) -> bool:
        with self._lock:
            today = (now_dt or datetime.now(UTC)).date().isoformat()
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
