"""In-memory rate limiting: per-client sliding window + a global daily cap.

Good enough for one container (Azure Container Apps with max 1 replica). With several
replicas you would move the counters to Redis, or use the platform's API gateway.
"""

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock


@dataclass(frozen=True)
class Decision:
    allowed: bool
    retry_after_seconds: int = 0
    reason: str = ""


class RateLimiter:
    def __init__(
        self,
        per_minute: int,
        daily_cap: int,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.per_minute = per_minute
        self.daily_cap = daily_cap
        self._clock = clock
        self._lock = Lock()
        self._recent: dict[str, deque[float]] = {}
        self._day = -1
        self._today = 0

    def check(self, client: str) -> Decision:
        """Record one request from ``client`` if it is allowed."""
        now = self._clock()
        with self._lock:
            day = int(now // 86_400)
            if day != self._day:
                self._day, self._today = day, 0
            if self._today >= self.daily_cap:
                wait = int((day + 1) * 86_400 - now) + 1
                return Decision(False, wait, "daily request cap reached")
            window = self._recent.setdefault(client, deque())
            while window and now - window[0] >= 60:
                window.popleft()
            if len(window) >= self.per_minute:
                return Decision(False, int(60 - (now - window[0])) + 1, "too many requests")
            window.append(now)
            self._today += 1
            return Decision(True)


def client_key(forwarded_for: str | None, peer: str | None) -> str:
    """First address in X-Forwarded-For (set by the Azure ingress), else the socket peer."""
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return peer or "unknown"
