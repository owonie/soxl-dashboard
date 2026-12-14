"""1분봉을 N분봉으로 묶는다. 세션 경계를 넘는 봉을 만들지 않는다."""
from __future__ import annotations

import pandas as pd

from soxl_dash.core.sessions import (
    EARLY_CLOSE_MIN,
    ET,
    PRE_OPEN_MIN,
    REGULAR_CLOSE_MIN,
    REGULAR_OPEN_MIN,
)

_AGG_COLUMNS = ["open", "high", "low", "close", "volume", "vwap", "trade_count", "trading_date", "session"]


def _resample_group(bars: pd.DataFrame, minutes: int, regular_close_min: int) -> pd.DataFrame:
    anchor_map = {"pre": PRE_OPEN_MIN, "regular": REGULAR_OPEN_MIN, "after": regular_close_min}
    df = bars[bars["session"].isin(list(anchor_map))].copy()
    if df.empty:
        return df.iloc[0:0][[c for c in _AGG_COLUMNS if c in df.columns]]
    minute_of_day = df.index.hour * 60 + df.index.minute
    anchor = df["session"].map(anchor_map).to_numpy()
    start_min = anchor + ((minute_of_day - anchor) // minutes) * minutes
    # 벽시계 시각으로 계산한 뒤 ET로 되돌린다 (거래 시간에는 전환 시각이 없다)
    wall = df.index.tz_localize(None).normalize() + pd.to_timedelta(start_min, unit="m")
    df["bar_start"] = wall.tz_localize(ET)
    df["_pv"] = df["vwap"] * df["volume"]
    extra = {"provisional": ("provisional", "max")} if "provisional" in df.columns else {}
    out = df.groupby("bar_start", sort=True).agg(
        **extra,
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
        trade_count=("trade_count", "sum"),
        _pv=("_pv", "sum"),
        trading_date=("trading_date", "first"),
        session=("session", "first"),
    )
    out["vwap"] = out["_pv"] / out["volume"]
    out.index.name = bars.index.name
    out = out.drop(columns="_pv")
    if extra:
        out["provisional"] = out["provisional"].astype(bool)
        out = out[[c for c in out.columns if c != "provisional"] + ["provisional"]]
    return out


def resample_bars(bars: pd.DataFrame, minutes: int, early_close_dates) -> pd.DataFrame:
    """참조 구현(reference.resample_bars)과 같은 식이고, 조기 폐장일은 13:00을 기준으로 따로 묶는다.

    early_close_dates: 조기 폐장일의 ET 날짜 목록(시간대 없는 날짜).
    """
    early = pd.DatetimeIndex(pd.to_datetime(list(early_close_dates))).normalize()
    is_early = bars.index.tz_localize(None).normalize().isin(early)
    parts = [
        _resample_group(bars[~is_early], minutes, REGULAR_CLOSE_MIN),
        _resample_group(bars[is_early], minutes, EARLY_CLOSE_MIN),
    ]
    parts = [p for p in parts if not p.empty]
    if not parts:
        return _resample_group(bars.iloc[0:0], minutes, REGULAR_CLOSE_MIN)
    return pd.concat(parts).sort_index()
