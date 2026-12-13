import numpy as np
import pandas as pd
import pytest

import algorithms_reference as ar
from soxl_dash.core.resample import resample_bars
from soxl_dash.core.sessions import assign_sessions, assign_trading_date, make_calendar

ET = "America/New_York"
CAL = make_calendar(["2026-11-25", "2026-11-27", "2026-11-30"], early=["2026-11-27"])
EARLY = pd.DatetimeIndex(["2026-11-27"])


def make_bars(days, seed=0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    parts = []
    for day in days:
        idx = pd.date_range(f"{day} 00:00", f"{day} 23:59", freq="1min", tz=ET)
        parts.append(idx)
    index = parts[0].append(parts[1:]) if len(parts) > 1 else parts[0]
    n = len(index)
    close = 50 + rng.normal(0, 0.05, n).cumsum()
    open_ = close + rng.normal(0, 0.02, n)
    high = np.maximum(open_, close) + rng.uniform(0, 0.05, n)
    low = np.minimum(open_, close) - rng.uniform(0, 0.05, n)
    df = pd.DataFrame(
        {
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": rng.integers(1, 1000, n).astype(float),
            "vwap": (high + low) / 2,
            "trade_count": rng.integers(1, 50, n),
        },
        index=index,
    )
    df["trading_date"] = assign_trading_date(df.index, CAL["date"]).to_numpy()
    df["session"] = assign_sessions(df.index, CAL)
    return df


def reference(bars, minutes, close_min=960):
    out = ar.resample_bars(bars, minutes, regular_close_min=close_min)
    return out


@pytest.mark.parametrize("minutes", [5, 15, 30, 60])
def test_normal_day_matches_reference(minutes):
    bars = make_bars(["2026-11-25"])
    got = resample_bars(bars, minutes, EARLY)
    exp = reference(bars, minutes)
    pd.testing.assert_frame_equal(got, exp, check_freq=False)


@pytest.mark.parametrize("minutes", [5, 30, 60])
def test_early_close_day_matches_reference_with_780(minutes):
    bars = make_bars(["2026-11-27"])
    got = resample_bars(bars, minutes, EARLY)
    exp = reference(bars, minutes, close_min=780)
    pd.testing.assert_frame_equal(got, exp, check_freq=False)


def test_mixed_days_equal_per_group_reference_sorted():
    bars = make_bars(["2026-11-25", "2026-11-27", "2026-11-30"], seed=3)
    got = resample_bars(bars, 30, EARLY)
    is_early = bars.index.tz_localize(None).normalize().isin(EARLY)
    exp = pd.concat([reference(bars[~is_early], 30, 960), reference(bars[is_early], 30, 780)]).sort_index()
    pd.testing.assert_frame_equal(got, exp, check_freq=False)
    assert got.index.is_monotonic_increasing


def test_regular_60min_bars_start_at_0930_and_last_is_30min():
    bars = make_bars(["2026-11-25"])
    got = resample_bars(bars, 60, EARLY)
    reg = got[got["session"] == "regular"]
    assert [t.strftime("%H:%M") for t in reg.index] == [
        "09:30", "10:30", "11:30", "12:30", "13:30", "14:30", "15:30",
    ]
    last = bars[(bars.index >= "2026-11-25 15:30") & (bars["session"] == "regular")]
    assert len(last) == 30
    assert reg["volume"].iloc[-1] == last["volume"].sum()


def test_no_bar_crosses_session_boundary():
    bars = make_bars(["2026-11-25"])
    got = resample_bars(bars, 60, EARLY)
    assert set(got["session"]) == {"pre", "regular", "after"}  # overnight is dropped
    # 04:00 pre bars end before 09:30; the last pre bar is the 08:00 bar (09:00-09:30 is 30 min)
    pre_starts = [t.strftime("%H:%M") for t in got[got["session"] == "pre"].index]
    assert pre_starts == ["04:00", "05:00", "06:00", "07:00", "08:00", "09:00"]


def test_early_close_after_session_anchored_at_13h():
    bars = make_bars(["2026-11-27"])
    got = resample_bars(bars, 60, EARLY)
    after = got[got["session"] == "after"]
    assert [t.strftime("%H:%M") for t in after.index] == ["13:00", "14:00", "15:00", "16:00"]


def test_input_not_modified():
    bars = make_bars(["2026-11-25"])
    before = bars.copy(deep=True)
    resample_bars(bars, 5, EARLY)
    pd.testing.assert_frame_equal(bars, before)


def test_vwap_is_volume_weighted():
    bars = make_bars(["2026-11-25"])
    got = resample_bars(bars, 5, EARLY)
    first = bars[(bars.index >= "2026-11-25 09:30") & (bars.index < "2026-11-25 09:35")]
    expect = (first["vwap"] * first["volume"]).sum() / first["volume"].sum()
    assert got.loc[pd.Timestamp("2026-11-25 09:30", tz=ET), "vwap"] == pytest.approx(expect)
