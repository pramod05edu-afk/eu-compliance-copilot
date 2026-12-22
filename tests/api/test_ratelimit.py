from compliance_copilot.api.ratelimit import RateLimiter, client_key


class Clock:
    def __init__(self, now: float = 1_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_per_client_window() -> None:
    clock = Clock()
    limiter = RateLimiter(per_minute=2, daily_cap=100, clock=clock)
    assert limiter.check("a").allowed
    assert limiter.check("a").allowed
    blocked = limiter.check("a")
    assert not blocked.allowed and blocked.reason == "too many requests"
    assert 1 <= blocked.retry_after_seconds <= 61
    assert limiter.check("b").allowed  # other clients are independent
    clock.now += 60
    assert limiter.check("a").allowed  # the window slid


def test_daily_cap_is_global_and_resets_next_day() -> None:
    clock = Clock(86_400 * 10 + 5)
    limiter = RateLimiter(per_minute=10, daily_cap=2, clock=clock)
    assert limiter.check("a").allowed and limiter.check("b").allowed
    blocked = limiter.check("c")
    assert not blocked.allowed and blocked.reason == "daily request cap reached"
    clock.now = 86_400 * 11
    assert limiter.check("c").allowed


def test_client_key_prefers_forwarded_for() -> None:
    assert client_key("203.0.113.9, 10.0.0.1", "10.0.0.1") == "203.0.113.9"
    assert client_key(None, "127.0.0.1") == "127.0.0.1"
    assert client_key(None, None) == "unknown"
