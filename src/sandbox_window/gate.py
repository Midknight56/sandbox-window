"""One write a second. The Sandbox allows 1 write a second, so every write waits for its turn."""
from __future__ import annotations

import time
from collections.abc import Callable


class WriteGate:
    def __init__(self, min_interval: float = 1.0, monotonic: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self.min_interval = min_interval
        self._monotonic, self._sleep = monotonic, sleep
        self._last: float | None = None
        self.times: list[float] = []

    def wait(self) -> None:
        now = self._monotonic()
        if self._last is not None and now - self._last < self.min_interval:
            self._sleep(self.min_interval - (now - self._last))
            now = self._monotonic()
        self._last = now
        self.times.append(now)
