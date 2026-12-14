"""거래 시간(04:00~20:00 ET, 조기 폐장일은 17:00까지) 판정과 다음 프리마켓 시작 시각."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

ET = "America/New_York"
KST = "Asia/Seoul"


@dataclass(frozen=True)
class MarketState:
    state: str  # "trading" | "closed" | "holiday"
    next_open: pd.Timestamp | None
    label: str


def _open_ts(day: pd.Timestamp) -> pd.Timestamp:
    return pd.Timestamp(f"{day:%Y-%m-%d} 04:00", tz=ET)


def market_state(now: pd.Timestamp, calendar: pd.DataFrame) -> MarketState:
    now_et = now.tz_convert(ET)
    today = now_et.tz_localize(None).normalize()
    days = pd.DatetimeIndex(calendar["date"])
    early = set(pd.DatetimeIndex(calendar.loc[calendar["is_early_close"], "date"]))
    if today in days:
        end_hour = 17 if today in early else 20
        start = _open_ts(today)
        end = pd.Timestamp(f"{today:%Y-%m-%d} {end_hour}:00", tz=ET)
        if start <= now_et < end:
            return MarketState("trading", None, "거래 시간")
        state = "closed"
        later = days[days > today] if now_et >= end else days[days >= today]
    else:
        state = "holiday"
        later = days[days > today]
    nxt = _open_ts(later[0]) if len(later) else None
    word = "휴장" if state == "holiday" else "장 마감"
    if nxt is None:
        return MarketState(state, None, word)
    return MarketState(state, nxt, f"{word}. 다음 프리마켓 {nxt.tz_convert(KST):%Y-%m-%d %H:%M} KST")
