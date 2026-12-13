"""백필과 갱신이 함께 쓰는 부분: 재시도 호출기, 일봉·캘린더·기업 행위 갱신."""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

import pandas as pd

from soxl_dash.config import Settings
from soxl_dash.data.alpaca_client import MarketDataSource, classify
from soxl_dash.data.retry import RateLimiter, call_with_retry
from soxl_dash.data.store import Store

T = TypeVar("T")


class Fetcher:
    """속도 제한과 재시도를 한 번에 적용해 호출한다."""

    def __init__(self, limiter: RateLimiter, sleep: Callable[[float], None], max_retries: int) -> None:
        self.limiter = limiter
        self.sleep = sleep
        self.max_retries = max_retries

    def call(self, fn: Callable[[], T], estimate: Callable[[T], int] = lambda _r: 1) -> T:
        self.limiter.wait()
        result = call_with_retry(fn, classify, self.max_retries, self.sleep)
        self.limiter.record(estimate(result))
        return result


def refresh_reference_data(
    source: MarketDataSource,
    store: Store,
    settings: Settings,
    now: pd.Timestamp,
    fetcher: Fetcher,
    out: Callable[[str], None],
) -> None:
    """일봉(raw, all), 캘린더, 기업 행위를 받아 저장한다(요구사항 4.1, 4.4, 5.1)."""
    start = settings.history_start
    for symbol in settings.symbols:
        raw = fetcher.call(lambda s=symbol: source.fetch_daily(s, "raw", start))
        adj = fetcher.call(lambda s=symbol: source.fetch_daily(s, "all", start))
        res = store.write_daily(symbol, raw, adj)
        note = f"adj_factor 해시 변경: {res.previous_hash[:12]} -> {res.hash[:12]}" if res.changed_hash else \
            f"adj_factor 해시 {res.hash[:12]}"
        out(f"{symbol} 일봉 {len(raw)}행. {note}")
    calendar = fetcher.call(lambda: source.fetch_calendar(start, f"{now.year + 1}-12-31"))
    store.write_calendar(calendar)
    out(f"캘린더 {len(calendar)}일")
    actions = fetcher.call(lambda: source.fetch_corporate_actions(list(settings.symbols), start))
    store.write_corporate_actions(actions)
    out(f"기업 행위 {len(actions)}건")


def default_fetcher(settings: Settings, sleep: Callable[[float], None] = time.sleep,
                    limiter: RateLimiter | None = None) -> Fetcher:
    return Fetcher(limiter or RateLimiter(settings.alpaca.requests_per_minute), sleep, settings.alpaca.max_retries)
