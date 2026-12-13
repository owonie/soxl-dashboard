"""증분 갱신: 마지막 저장 시각(또는 최근 3거래일 전)부터 현재 16분 전까지 받는다."""
from __future__ import annotations

import time
from collections.abc import Callable

import pandas as pd

from soxl_dash.config import Settings
from soxl_dash.data.alpaca_client import MarketDataSource
from soxl_dash.data.backfill import fetch_month_range, month_windows
from soxl_dash.data.refresh import Fetcher, refresh_reference_data
from soxl_dash.data.retry import RateLimiter, estimate_requests
from soxl_dash.data.store import Store, WriteResult

ET = "America/New_York"
LONG_GAP = pd.Timedelta(days=30)


class UpdateError(Exception):
    pass


def refetch_start(calendar: pd.DataFrame, now: pd.Timestamp, trading_days: int) -> pd.Timestamp:
    """최근 N거래일의 첫 날의 전날 20:00 ET(야간 봉까지 포함)를 UTC 로 돌려준다."""
    today = now.tz_convert(ET).tz_localize(None).normalize()
    days = pd.DatetimeIndex(calendar["date"])
    days = days[days <= today]
    if len(days) == 0:
        return now
    first = days[max(len(days) - trading_days, 0)]
    return (first - pd.Timedelta(days=1) + pd.Timedelta(hours=20)).tz_localize(ET).tz_convert("UTC")


def run_update(
    source: MarketDataSource,
    store: Store,
    settings: Settings,
    now: pd.Timestamp | None = None,
    out: Callable[[str], None] = print,
    sleep: Callable[[float], None] = time.sleep,
    limiter: RateLimiter | None = None,
) -> dict[str, WriteResult]:
    now = now if now is not None else pd.Timestamp.now(tz="UTC")
    delay = pd.Timedelta(minutes=settings.alpaca.sip_delay_minutes)
    fetcher = Fetcher(limiter or RateLimiter(settings.alpaca.requests_per_minute), sleep, settings.alpaca.max_retries)
    calendar = store.load_calendar()
    results: dict[str, WriteResult] = {}
    for symbol in settings.symbols:
        last = store.last_ts(symbol)
        if last is None:
            raise UpdateError(f"{symbol} 봉이 없습니다. backfill 을 먼저 실행하세요.")
        if now - last > LONG_GAP:
            new = changed = 0
            for _month, start, month_end in month_windows(last, now):
                _, written = fetch_month_range(source, store, fetcher, symbol, start, month_end, now, delay, out)
                new += written.new
                changed += written.changed
            results[symbol] = WriteResult(new=new, changed=changed)
        else:
            start = min(last, refetch_start(calendar, now, settings.alpaca.refetch_days))
            end = now - delay
            bars = fetcher.call(lambda s=symbol, a=start: source.fetch_bars(s, a, end),
                                lambda df: estimate_requests(len(df)))
            results[symbol] = store.write_bars(symbol, bars) if len(bars) else WriteResult(0, 0)
        res = results[symbol]
        out(f"{symbol} 새 행 {res.new} 바뀐 행 {res.changed} 마지막 봉 {store.last_ts(symbol):%Y-%m-%d %H:%M}Z")
    refresh_reference_data(source, store, settings, now, fetcher, out)
    return results
