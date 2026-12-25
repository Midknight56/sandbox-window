"""A token bucket for the Partner Central MCP server limits."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable


class TokenBucket:
    """Holds up to `burst` tokens and refills `rate_per_minute` tokens a minute."""

    def __init__(self, rate_per_minute: float, burst: int,
                 now: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        if rate_per_minute <= 0:
            raise ValueError("rate_per_minute must be above 0")
        if burst < 1:
            raise ValueError("burst must be 1 or more")
        self.rate_per_minute = rate_per_minute
        self.burst = burst
        self._now = now
        self._sleep = sleep
        self._tokens = float(burst)
        self._last = now()
        self._lock = threading.Lock()

    def _refill(self) -> None:
        current = self._now()
        elapsed = max(0.0, current - self._last)
        self._last = current
        self._tokens = min(float(self.burst), self._tokens + elapsed * self.rate_per_minute / 60.0)

    def acquire(self) -> None:
        """Wait until one token is free, then take it."""
        while True:
            with self._lock:
                self._refill()
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                wait = (1.0 - self._tokens) * 60.0 / self.rate_per_minute
            self._sleep(wait)


# Limits from the Partner Central MCP server guide: sendMessage 2 a minute (burst 10), other calls 10 a minute (burst 20).
AGENT_MESSAGES = TokenBucket(2, 10)
AGENT_OTHER = TokenBucket(10, 20)
