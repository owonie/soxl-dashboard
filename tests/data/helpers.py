"""합성 자료 만들기. 네트워크와 키를 쓰지 않는다."""
from __future__ import annotations

import numpy as np
import pandas as pd

ET = "America/New_York"
T0 = pd.Timestamp("2026-12-01 12:00", tz="UTC")


def minute_bars(
    day: str,
    start: str = "09:30",
    end: str = "15:59",
    base: float = 50.0,
    fetched_at: pd.Timestamp = T0,
    feed: str = "sip",
    seed: int = 0,
) -> pd.DataFrame:
    """ET 날짜 하나의 1분봉(우리 스키마: ts UTC 열)."""
    idx = pd.date_range(f"{day} {start}", f"{day} {end}", freq="1min", tz=ET).tz_convert("UTC")
    rng = np.random.default_rng(seed)
    n = len(idx)
    close = base + rng.normal(0, 0.02, n).cumsum()
    open_ = close + rng.normal(0, 0.01, n)
    high = np.maximum(open_, close) + rng.uniform(0, 0.03, n)
    low = np.minimum(open_, close) - rng.uniform(0, 0.03, n)
    return pd.DataFrame(
        {
            "ts": idx,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": rng.integers(100, 5000, n).astype(float),
            "trade_count": rng.integers(1, 80, n).astype("int64"),
            "vwap": (high + low) / 2,
            "feed": feed,
            "fetched_at": fetched_at,
        }
    )


def daily_frames(dates, closes, adj_closes=None, volume=1_000_000.0):
    """일봉 raw 와 adjustment=all 두 DataFrame (date 는 시간대 없는 날짜)."""
    d = pd.to_datetime(list(dates))
    closes = np.asarray(closes, dtype=float)
    adj = closes if adj_closes is None else np.asarray(adj_closes, dtype=float)
    raw = pd.DataFrame(
        {
            "date": d,
            "open": closes,
            "high": closes * 1.01,
            "low": closes * 0.99,
            "close": closes,
            "volume": volume,
        }
    )
    adj_df = raw.copy()
    adj_df["close"] = adj
    return raw, adj_df
