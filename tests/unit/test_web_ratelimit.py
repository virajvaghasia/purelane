"""The web demo's per-visitor rate limit (apps/web ratelimit.py)."""

from __future__ import annotations

import threading

import pytest

from purelane_web.config import WebConfig
from purelane_web.ratelimit import RateLimiter


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_window_slides_and_refusals_do_not_count() -> None:
    clock = Clock()
    limit = RateLimiter(2, clock=clock)
    assert limit.take("a") is None
    clock.now += 10
    assert limit.take("a") is None
    clock.now += 5
    assert limit.take("a") == 45  # the first check leaves the window at 1060
    clock.now += 44
    assert limit.take("a") == 1
    clock.now += 1  # exactly 60 s after the first check
    assert limit.take("a") is None
    assert limit.take("a") == 10  # now the second (at 1010) is the oldest
    assert limit.take("b") is None  # visitors are counted apart


def test_visitor_table_is_bounded() -> None:
    clock = Clock()
    limit = RateLimiter(5, max_visitors=2, clock=clock)
    assert limit.take("a") is None
    assert limit.take("b") is None
    assert limit.take("c") == 60  # both active: no room
    assert len(limit) == 2
    clock.now += 60
    assert limit.take("c") is None  # a and b were idle a full minute and are forgotten
    assert len(limit) == 1


def test_idle_visitors_are_forgotten_within_two_minutes() -> None:
    clock = Clock()
    limit = RateLimiter(5, clock=clock)
    assert limit.take("a") is None
    clock.now += 61
    assert limit.take("b") is None  # the sweep drops a (idle a full minute)
    assert len(limit) == 1
    clock.now += 30
    assert limit.take("b") is None
    assert len(limit) == 1


def test_threads_never_exceed_the_limit() -> None:
    limit = RateLimiter(50)
    allowed: list[bool] = []
    lock = threading.Lock()

    def worker() -> None:
        for _ in range(20):
            ok = limit.take("x") is None
            with lock:
                allowed.append(ok)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(allowed) == 50


def test_bad_limits_are_refused() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        RateLimiter(0)
    with pytest.raises(ValueError, match="at least 1"):
        RateLimiter(1, max_visitors=0)


def test_config_reads_the_public_limits() -> None:
    cfg = WebConfig.from_env(
        {
            "PURELANE_WEB_RATE_LIMIT": "20",
            "PURELANE_WEB_TRUST_PROXY": "1",
            "PURELANE_WEB_MAX_CHARS": "4000",
        }
    )
    assert (cfg.rate_limit, cfg.trust_proxy, cfg.max_chars) == (20, True, 4000)
    defaults = WebConfig.from_env({})
    assert (defaults.rate_limit, defaults.trust_proxy) == (None, False)
    with pytest.raises(ValueError, match="RATE_LIMIT"):
        WebConfig(rate_limit=0)
    with pytest.raises(ValueError, match="MAX_CHARS"):
        WebConfig(max_chars=0)
    with pytest.raises(ValueError, match="MAX_CHARS"):
        WebConfig(max_chars=8001)
