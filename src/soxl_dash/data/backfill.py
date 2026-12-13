"""종목·월 단위로 1분봉을 받는다. 완전히 지난 달만 끝난 것으로 기록해 이어 받을 수 있게 한다."""
from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from soxl_dash.config import Settings
from soxl_dash.data.alpaca_client import MarketDataSource
from soxl_dash.data.refresh import Fetcher, refresh_reference_data
from soxl_dash.data.retry import RateLimiter, estimate_requests
from soxl_dash.data.store import Store, WriteResult

STATE_VERSION = 1


class BackfillStopped(Exception):
    """어느 종목·월 단위에서 멈췄는지 담는다."""


def state_path(store: Store) -> Path:
    return store.root / "_state" / "backfill.json"


def load_state(store: Store) -> dict[str, list[str]]:
    p = state_path(store)
    if not p.is_file():
        return {}
    return json.loads(p.read_text(encoding="utf-8")).get("done", {})


def save_state(store: Store, done: dict[str, list[str]]) -> None:
    p = state_path(store)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    try:
        tmp.write_text(json.dumps({"version": STATE_VERSION, "done": done}, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, p)
    finally:
        if tmp.exists():
            tmp.unlink()


def month_windows(start: pd.Timestamp, now: pd.Timestamp) -> list[tuple[str, pd.Timestamp, pd.Timestamp]]:
    """(월 이름, 요청 시작, 월의 끝) 목록. 월의 끝은 다음 달 1일 00:00 UTC 에서 1초를 뺀 시각이다."""
    out = []
    cur = pd.Timestamp(start.year, start.month, 1, tz="UTC")
    while cur <= now:
        nxt = cur + pd.offsets.MonthBegin(1)
        out.append((f"{cur:%Y-%m}", max(cur, start), nxt - pd.Timedelta(seconds=1)))
        cur = nxt
    return out


def fetch_month_range(
    source: MarketDataSource,
    store: Store,
    fetcher: Fetcher,
    symbol: str,
    start: pd.Timestamp,
    month_end: pd.Timestamp,
    now: pd.Timestamp,
    delay: pd.Timedelta,
    out: Callable[[str], None],
) -> tuple[bool, WriteResult]:
    """한 단위를 받아 저장한다. (완전히 지난 달인가, 쓰기 결과)."""
    end = min(month_end, now - delay)
    rows = 0
    last = "-"
    written = WriteResult(0, 0)
    if start <= end:
        bars = fetcher.call(lambda: source.fetch_bars(symbol, start, end), lambda df: estimate_requests(len(df)))
        rows = len(bars)
        if rows:
            written = store.write_bars(symbol, bars)
            last = f"{pd.Timestamp(bars['ts'].max()):%Y-%m-%d %H:%M}Z"
    out(f"{symbol} {start:%Y-%m-%d}~{end:%Y-%m-%d} 행 {rows} 마지막 봉 {last}")
    return now - month_end > delay, written


def run_backfill(
    source: MarketDataSource,
    store: Store,
    settings: Settings,
    start: str,
    now: pd.Timestamp | None = None,
    out: Callable[[str], None] = print,
    sleep: Callable[[float], None] = time.sleep,
    limiter: RateLimiter | None = None,
) -> None:
    now = now if now is not None else pd.Timestamp.now(tz="UTC")
    start_ts = pd.Timestamp(start, tz="UTC")
    delay = pd.Timedelta(minutes=settings.alpaca.sip_delay_minutes)
    fetcher = Fetcher(limiter or RateLimiter(settings.alpaca.requests_per_minute), sleep, settings.alpaca.max_retries)
    done = load_state(store)
    for symbol in settings.symbols:
        finished = set(done.get(symbol, []))
        for month, unit_start, month_end in month_windows(start_ts, now):
            if month in finished:
                continue
            try:
                complete, _ = fetch_month_range(source, store, fetcher, symbol, unit_start, month_end, now, delay, out)
            except Exception as exc:  # noqa: BLE001
                raise BackfillStopped(f"{symbol} {month} 에서 멈췄습니다: {type(exc).__name__}") from exc
            if complete:
                finished.add(month)
                done[symbol] = sorted(finished)
                save_state(store, done)
    refresh_reference_data(source, store, settings, now, fetcher, out)
