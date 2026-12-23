"""Time helpers. The monthly lock falls at 00:00:00 UTC on day 8 of the next month."""
from __future__ import annotations

import math
from collections.abc import Callable
from datetime import datetime, timezone

_default_now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
_now_fn: Callable[[], datetime] = _default_now


def utcnow() -> datetime:
    return _now_fn()


def set_clock(fn: Callable[[], datetime]) -> None:
    """Replace the clock (tests)."""
    global _now_fn
    _now_fn = fn


def reset_clock() -> None:
    global _now_fn
    _now_fn = _default_now


def _need_aware(now: datetime) -> None:
    if now.tzinfo is None:
        raise ValueError("A time with no zone is not accepted. Use UTC.")


def lock_time(year: int, month: int) -> datetime:
    """When the month stops taking changes."""
    if not 1 <= month <= 12:
        raise ValueError(f"month must be 1 to 12, got {month}")
    year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return datetime(year, month, 8, 0, 0, 0, tzinfo=timezone.utc)


def days_left(now: datetime, year: int, month: int) -> int:
    """Whole days until the lock, counting a part day as one. Zero once locked."""
    _need_aware(now)
    seconds = (lock_time(year, month) - now).total_seconds()
    if seconds <= 0:
        return 0
    return math.ceil(seconds / 86400)


def is_open(now: datetime, year: int, month: int) -> bool:
    """True for the current month, any later month, and last month until its lock."""
    _need_aware(now)
    now = now.astimezone(timezone.utc)
    if (year, month) >= (now.year, now.month):
        return True
    return now < lock_time(year, month)
