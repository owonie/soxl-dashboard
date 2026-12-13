import pytest

from soxl_dash.data.retry import (
    RateLimiter,
    RetryDecision,
    RetryExhausted,
    call_with_retry,
    estimate_requests,
    parse_reset_wait,
)


class Clock:
    def __init__(self):
        self.t = 1_000_000.0
        self.sleeps: list[float] = []

    def now(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


# ---- estimate_requests -----------------------------------------------------

@pytest.mark.parametrize("rows, n", [(0, 1), (1, 1), (9_999, 1), (10_000, 2), (25_000, 3)])
def test_estimate_requests(rows, n):
    assert estimate_requests(rows) == n


# ---- RateLimiter -----------------------------------------------------------

def test_rate_limiter_never_exceeds_limit_in_any_60s_window():
    c = Clock()
    rl = RateLimiter(per_minute=120, clock=c.now, sleep=c.sleep)
    stamps = []
    for _ in range(500):
        rl.wait()
        stamps.append(c.now())
        rl.record(1)
    for i, t in enumerate(stamps):
        in_window = [x for x in stamps if t - 60 < x <= t]
        assert len(in_window) <= 120, (i, len(in_window))
    assert c.t - 1_000_000.0 > 60  # it really had to wait


def test_rate_limiter_counts_estimated_multi_page_units():
    c = Clock()
    rl = RateLimiter(per_minute=10, clock=c.now, sleep=c.sleep)
    rl.record(10)  # one unit used the whole minute
    rl.wait()
    assert c.t - 1_000_000.0 == pytest.approx(60.0, abs=1.0)


def test_rate_limiter_no_wait_below_limit():
    c = Clock()
    rl = RateLimiter(per_minute=120, clock=c.now, sleep=c.sleep)
    rl.record(5)
    rl.wait()
    assert c.sleeps == []


# ---- parse_reset_wait ------------------------------------------------------

def test_reset_as_unix_time():
    assert parse_reset_wait({"X-RateLimit-Reset": "1800000030"}, now=1_800_000_000.0) == pytest.approx(30.0)


def test_reset_as_seconds_remaining():
    assert parse_reset_wait({"X-RateLimit-Reset": "12"}, now=1_800_000_000.0) == pytest.approx(12.0)


def test_reset_header_case_insensitive():
    assert parse_reset_wait({"x-ratelimit-reset": "5"}, now=0.0) == pytest.approx(5.0)


@pytest.mark.parametrize("headers", [{}, {"X-RateLimit-Reset": "soon"}, {"X-RateLimit-Reset": ""}, None])
def test_reset_unparseable_returns_none(headers):
    assert parse_reset_wait(headers, now=0.0) is None


def test_reset_in_the_past_is_zero():
    assert parse_reset_wait({"X-RateLimit-Reset": "1799999990"}, now=1_800_000_000.0) == 0.0


def test_reset_capped_at_120_seconds():
    assert parse_reset_wait({"X-RateLimit-Reset": "1800000900"}, now=1_800_000_000.0) == 120.0
    assert parse_reset_wait({"X-RateLimit-Reset": "900"}, now=1_800_000_000.0) == 120.0


# ---- call_with_retry -------------------------------------------------------

class Flaky:
    def __init__(self, failures):
        self.failures = list(failures)
        self.calls = 0

    def __call__(self):
        self.calls += 1
        if self.failures:
            raise self.failures.pop(0)
        return "ok"


def classify_by_type(exc):
    if isinstance(exc, RuntimeError):
        return RetryDecision("transient")
    if isinstance(exc, TimeoutError):
        return RetryDecision("rate_limit", 7.0)
    if isinstance(exc, LookupError):
        return RetryDecision("rate_limit", None)  # 429 without usable header
    return RetryDecision("fatal")


def test_success_first_try():
    c = Clock()
    assert call_with_retry(Flaky([]), classify_by_type, max_retries=5, sleep=c.sleep) == "ok"
    assert c.sleeps == []


def test_rate_limit_waits_given_seconds_then_retries_same_call():
    c = Clock()
    f = Flaky([TimeoutError()])
    assert call_with_retry(f, classify_by_type, max_retries=5, sleep=c.sleep) == "ok"
    assert c.sleeps == [7.0] and f.calls == 2


def test_rate_limit_without_header_uses_exponential_backoff():
    c = Clock()
    f = Flaky([LookupError(), LookupError(), LookupError()])
    call_with_retry(f, classify_by_type, max_retries=5, sleep=c.sleep)
    assert c.sleeps == [1, 2, 4]


def test_transient_backoff_1_2_4_8_16_then_exhausted():
    c = Clock()
    f = Flaky([RuntimeError("a")] * 6)
    with pytest.raises(RetryExhausted) as ei:
        call_with_retry(f, classify_by_type, max_retries=5, sleep=c.sleep)
    assert c.sleeps == [1, 2, 4, 8, 16]
    assert f.calls == 6  # first try + 5 retries
    assert isinstance(ei.value.__cause__, RuntimeError)


def test_succeeds_on_last_allowed_retry():
    c = Clock()
    f = Flaky([RuntimeError()] * 5)
    assert call_with_retry(f, classify_by_type, max_retries=5, sleep=c.sleep) == "ok"


def test_fatal_is_raised_immediately_without_retry():
    c = Clock()
    f = Flaky([ValueError("401")])
    with pytest.raises(ValueError):
        call_with_retry(f, classify_by_type, max_retries=5, sleep=c.sleep)
    assert f.calls == 1 and c.sleeps == []
