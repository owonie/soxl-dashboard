"""재시도와 속도 제한. alpaca 를 가져오지 않는 순수 함수와 작은 클래스."""
from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TypeVar

T = TypeVar("T")

PAGE_SIZE = 10_000
MAX_RESET_WAIT = 120.0
_UNIX_TIME_THRESHOLD = 1e9


class RetryExhausted(Exception):
    """재시도 횟수를 다 썼다. __cause__ 에 마지막 원인이 있다."""


@dataclass(frozen=True)
class RetryDecision:
    kind: str  # "rate_limit" | "transient" | "fatal"
    wait: float | None = None


def estimate_requests(rows: int) -> int:
    """SDK 가 페이지를 안에서 이어 받아 요청 수를 모르므로 행 수로 추정한다."""
    return rows // PAGE_SIZE + 1


class RateLimiter:
    """슬라이딩 60초 창에서 요청 수가 per_minute 을 넘지 않게 한다."""

    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.per_minute = per_minute
        self._clock = clock
        self._sleep = sleep
        self._events: deque[tuple[float, int]] = deque()

    def _prune(self, now: float) -> None:
        while self._events and self._events[0][0] <= now - 60.0:
            self._events.popleft()

    def record(self, n: int = 1) -> None:
        self._events.append((self._clock(), n))

    def wait(self) -> None:
        while True:
            now = self._clock()
            self._prune(now)
            if sum(n for _, n in self._events) < self.per_minute:
                return
            self._sleep(max(self._events[0][0] + 60.0 - now, 0.001))


def parse_reset_wait(headers: Mapping[str, str] | None, now: float) -> float | None:
    """X-RateLimit-Reset 을 기다릴 초로 바꾼다. Unix 시각과 남은 초를 모두 해석한다. 못 읽으면 None."""
    if not headers:
        return None
    value = None
    for k, v in headers.items():
        if k.lower() == "x-ratelimit-reset":
            value = v
            break
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    wait = number - now if number >= _UNIX_TIME_THRESHOLD else number
    return min(max(wait, 0.0), MAX_RESET_WAIT)


def call_with_retry(
    fn: Callable[[], T],
    classify: Callable[[Exception], RetryDecision],
    max_retries: int = 5,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    retries = 0
    while True:
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - classify 가 걸러낸다
            decision = classify(exc)
            if decision.kind == "fatal":
                raise
            if retries >= max_retries:
                raise RetryExhausted(f"{max_retries}번 다시 시도했지만 실패했습니다") from exc
            if decision.kind == "rate_limit" and decision.wait is not None:
                wait = decision.wait
            else:
                wait = float(2**retries)
            sleep(wait)
            retries += 1
