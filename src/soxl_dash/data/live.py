"""최근 구간 갱신: 확정(SIP)은 저장소에 더하고, 최근 15분의 잠정(IEX)은 메모리로만 돌려준다.

화면이 죽지 않도록 Alpaca 오류는 예외로 올리지 않고 결과에 기록한다(스펙 06 요구사항 7).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from soxl_dash.config import Settings
from soxl_dash.data.alpaca_client import MarketDataSource, classify, describe_error, is_subscription_error
from soxl_dash.data.store import Store

MAX_END_PULLBACKS = 3


@dataclass
class LiveResult:
    provisional: dict[str, pd.DataFrame] = field(default_factory=dict)
    error: str | None = None
    error_at: pd.Timestamp | None = None
    rate_limited: bool = False
    fallback_to_iex: bool = False
    notice: str | None = None
    confirmed_end: pd.Timestamp | None = None


def _fetch_sip(source: MarketDataSource, symbol: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """403 이면 확정 구간의 끝을 1분씩 앞으로 당겨 다시 요청한다(최대 3번)."""
    for attempt in range(MAX_END_PULLBACKS + 1):
        try:
            return source.fetch_bars(symbol, start, end, feed="sip")
        except Exception as exc:  # noqa: BLE001
            if is_subscription_error(exc) and attempt < MAX_END_PULLBACKS:
                end = end - pd.Timedelta(minutes=1)
                continue
            raise
    raise AssertionError("unreachable")


def refresh_live(
    source: MarketDataSource,
    store: Store,
    settings: Settings,
    now: pd.Timestamp,
    live_feed: str = "iex",
) -> LiveResult:
    result = LiveResult()
    delay = pd.Timedelta(minutes=settings.alpaca.sip_delay_minutes)
    cutoff = now - delay
    mode = live_feed
    for symbol in settings.symbols:
        last = store.last_ts(symbol)
        if last is None:
            continue
        try:
            if mode == "sip":
                try:
                    bars = source.fetch_bars(symbol, last, now, feed="sip")
                    if len(bars):
                        store.write_bars(symbol, bars)
                    result.confirmed_end = store.last_ts(symbol)
                    continue
                except Exception as exc:  # noqa: BLE001
                    if not is_subscription_error(exc):
                        raise
                    mode = "iex"
                    result.fallback_to_iex = True
                    result.notice = "SIP 실시간 구독을 확인하세요(403). 무료 방식(확정 15분 지연 + IEX 잠정)으로 동작합니다."
            if last < cutoff:  # 저장된 마지막 봉이 이미 확정 구간의 끝이면 SIP 호출을 건너뛴다(start > end 는 400)
                bars = _fetch_sip(source, symbol, last, cutoff)
                if len(bars):
                    store.write_bars(symbol, bars)
            result.confirmed_end = store.last_ts(symbol)
            tail = source.fetch_bars(symbol, cutoff, now, feed="iex")
            result.provisional[symbol] = tail.drop_duplicates("ts", keep="last").reset_index(drop=True)
        except Exception as exc:  # noqa: BLE001 - 화면으로 올리지 않는다
            result.error = describe_error(exc)
            result.error_at = now
            if classify(exc).kind == "rate_limit":
                result.rate_limited = True
                break
    return result
