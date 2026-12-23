from pckit import ratelimit


class Clock:
    def __init__(self):
        self.t = 0.0
        self.slept = []

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.t += seconds


def make(rate, burst):
    clock = Clock()
    return ratelimit.TokenBucket(rate, burst, now=clock.now, sleep=clock.sleep), clock


def test_bucket_allows_burst_of_10():
    bucket, clock = make(2, 10)
    for _ in range(10):
        bucket.acquire()
    assert clock.slept == []


def test_bucket_blocks_until_token():
    bucket, clock = make(2, 10)
    for _ in range(10):
        bucket.acquire()
    bucket.acquire()
    assert len(clock.slept) >= 1
    assert abs(sum(clock.slept) - 30.0) < 0.01


def test_bucket_refills_over_time():
    bucket, clock = make(2, 10)
    for _ in range(10):
        bucket.acquire()
    clock.t += 60
    bucket.acquire()
    bucket.acquire()
    assert clock.slept == []


def test_bucket_never_holds_more_than_burst():
    bucket, clock = make(2, 3)
    clock.t += 3600
    for _ in range(3):
        bucket.acquire()
    bucket.acquire()
    assert abs(sum(clock.slept) - 30.0) < 0.01


def test_sustained_rate_is_two_a_minute():
    bucket, clock = make(2, 1)
    for _ in range(5):
        bucket.acquire()
    assert abs(clock.t - 120.0) < 0.01


def test_module_buckets_have_the_documented_limits():
    assert ratelimit.AGENT_MESSAGES.rate_per_minute == 2 and ratelimit.AGENT_MESSAGES.burst == 10
    assert ratelimit.AGENT_OTHER.rate_per_minute == 10 and ratelimit.AGENT_OTHER.burst == 20


def test_bad_arguments():
    import pytest
    with pytest.raises(ValueError):
        ratelimit.TokenBucket(0, 1)
    with pytest.raises(ValueError):
        ratelimit.TokenBucket(1, 0)
