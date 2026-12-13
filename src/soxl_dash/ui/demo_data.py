"""화면을 눈으로 확인하기 위한 합성 저장소를 만든다. 실제 시세가 아니다.

사용: uv run python -m soxl_dash.ui.demo_data data_demo
      SOXL_DASH_DATA_DIR=data_demo uv run streamlit run src/soxl_dash/ui/app.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from soxl_dash.core.sessions import make_calendar
from soxl_dash.data.store import Store

ET = "America/New_York"
FETCHED = pd.Timestamp("2026-12-12 00:00", tz="UTC")


def build_demo_store(path: str | Path, days: int = 45, end: str = "2026-12-11") -> Store:
    store = Store(path)
    trading = pd.bdate_range(end=end, periods=days)
    all_days = pd.bdate_range("2026-01-01", "2027-12-31")
    store.write_calendar(make_calendar(all_days))
    rng = np.random.default_rng(11)
    day_ret = rng.normal(0, 0.02, len(trading))
    for sym, sign, base in (("SOXL", 1.0, 30.0), ("SOXS", -1.0, 54.0)):
        frames, closes = [], []
        price = base
        for d, r in zip(trading, day_ret):
            idx = pd.date_range(f"{d:%Y-%m-%d} 04:00", f"{d:%Y-%m-%d} 19:59", freq="1min", tz=ET)
            n = len(idx)
            drift = np.linspace(0, 3 * sign * r, n)
            noise = rng.normal(0, 0.0007, n).cumsum()
            close = price * (1 + drift + noise)
            open_ = np.r_[price, close[:-1]]
            high = np.maximum(open_, close) * (1 + rng.uniform(0, 0.0006, n))
            low = np.minimum(open_, close) * (1 - rng.uniform(0, 0.0006, n))
            m = idx.hour * 60 + idx.minute
            vol = rng.integers(200, 3000, n) * np.where((m >= 570) & (m < 960), 8, 1)
            frames.append(pd.DataFrame({
                "ts": idx.tz_convert("UTC"), "open": open_, "high": high, "low": low, "close": close,
                "volume": vol.astype(float), "trade_count": (vol // 20 + 1).astype("int64"),
                "vwap": (high + low + close) / 3, "feed": "sip", "fetched_at": FETCHED}))
            closes.append(close[(m == 959)][0])
            price = close[-1]
        store.write_bars(sym, pd.concat(frames, ignore_index=True))
        raw = pd.DataFrame({"date": trading, "open": closes, "high": np.array(closes) * 1.01,
                            "low": np.array(closes) * 0.99, "close": closes, "volume": 5e6})
        store.write_daily(sym, raw, raw)
    store.write_corporate_actions(pd.DataFrame({c: pd.Series(dtype="float64") for c in
                                                ["symbol", "type", "ex_date", "process_date", "old_rate", "new_rate", "raw_json"]}))
    return store


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "data_demo"
    build_demo_store(target)
    print(f"합성 저장소를 만들었습니다: {target}")
