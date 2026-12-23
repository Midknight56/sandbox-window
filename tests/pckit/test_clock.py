from datetime import datetime, timedelta, timezone

import pytest

from pckit import clock

UTC = timezone.utc


def test_lock_time_for_december_2026():
    assert clock.lock_time(2026, 12) == datetime(2027, 1, 8, 0, 0, 0, tzinfo=UTC)


def test_lock_time_for_other_months():
    assert clock.lock_time(2027, 1) == datetime(2027, 2, 8, tzinfo=UTC)
    assert clock.lock_time(2027, 6) == datetime(2027, 7, 8, tzinfo=UTC)


def test_is_open_cases():
    now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
    assert clock.is_open(now, 2026, 12) is True      # current month
    assert clock.is_open(now, 2027, 1) is True       # later month
    assert clock.is_open(now, 2026, 11) is False     # last month, past day 7
    assert clock.is_open(now, 2026, 10) is False     # older
    early = datetime(2027, 1, 3, 9, 0, tzinfo=UTC)
    assert clock.is_open(early, 2026, 12) is True    # last month, before day 8
    assert clock.is_open(early, 2026, 11) is False


def test_lock_edge():
    last_open = datetime(2027, 1, 7, 23, 59, 59, tzinfo=UTC)
    first_closed = datetime(2027, 1, 8, 0, 0, 0, tzinfo=UTC)
    assert clock.is_open(last_open, 2026, 12) is True
    assert clock.is_open(first_closed, 2026, 12) is False


def test_year_boundary():
    now = datetime(2027, 1, 2, tzinfo=UTC)
    assert clock.is_open(now, 2026, 12) is True
    assert clock.is_open(now, 2026, 11) is False


def test_days_left():
    now = datetime(2027, 1, 1, 12, 0, tzinfo=UTC)
    assert clock.days_left(now, 2026, 12) == 7      # 6.5 days, counted up
    assert clock.days_left(datetime(2027, 1, 7, 23, 0, tzinfo=UTC), 2026, 12) == 1
    assert clock.days_left(datetime(2027, 1, 8, tzinfo=UTC), 2026, 12) == 0
    assert clock.days_left(datetime(2027, 3, 1, tzinfo=UTC), 2026, 12) == 0


def test_naive_datetime_refused():
    with pytest.raises(ValueError):
        clock.is_open(datetime(2026, 12, 21), 2026, 12)
    with pytest.raises(ValueError):
        clock.days_left(datetime(2026, 12, 21), 2026, 12)


def test_utcnow_is_aware_and_replaceable():
    assert clock.utcnow().tzinfo is not None
    fixed = datetime(2026, 12, 25, tzinfo=UTC)
    clock.set_clock(lambda: fixed)
    try:
        assert clock.utcnow() == fixed
    finally:
        clock.reset_clock()
    assert clock.utcnow() != fixed


def test_bad_month():
    with pytest.raises(ValueError):
        clock.lock_time(2026, 13)
