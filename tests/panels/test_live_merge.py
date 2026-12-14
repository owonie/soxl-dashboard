import numpy as np
import pandas as pd
import pytest

from soxl_dash.core.resample import resample_bars
from soxl_dash.core.sessions import make_calendar
from soxl_dash.panels.live_merge import merge_provisional

ET = "America/New_York"
CAL = make_calendar(["2026-12-11", "2026-12-14"])


def confirmed(n=10, start="2026-12-14 09:30"):
    idx = pd.date_range(start, periods=n, freq="1min", tz=ET)
    df = pd.DataFrame({"open": 10.0, "high": 10.5, "low": 9.5, "close": 10.2, "volume": 100.0, "vwap": 10.1,
                       "trade_count": 5, "trading_date": pd.Timestamp("2026-12-14"), "session": "regular"}, index=idx)
    df.index.name = "ts"
    return df


def provisional(start="2026-12-14 09:38", n=6, price=11.0):
    idx = pd.date_range(start, periods=n, freq="1min", tz=ET).tz_convert("UTC")
    return pd.DataFrame({"ts": idx, "open": price, "high": price + .1, "low": price - .1, "close": price + .05,
                         "volume": 7.0, "trade_count": 1, "vwap": price, "feed": "iex", "fetched_at": idx[-1]})


def test_provisional_bars_after_confirmed_are_appended_and_flagged():
    out = merge_provisional(confirmed(), provisional(), CAL, ("pre", "regular", "after"))
    assert out["provisional"].dtype == bool
    assert out["provisional"].tolist() == [False] * 10 + [True] * 4  # 09:38, 09:39 는 확정과 겹쳐 버린다
    assert out.index.is_monotonic_increasing and out.index.is_unique
    assert str(out.index.tz) == ET


def test_same_time_provisional_is_dropped_in_favour_of_confirmed():
    out = merge_provisional(confirmed(), provisional(start="2026-12-14 09:35", n=3), CAL, ("regular",))
    assert out["provisional"].sum() == 0  # 09:35~09:37 모두 확정 구간 안
    assert out.loc[pd.Timestamp("2026-12-14 09:35", tz=ET), "close"] == 10.2


def test_provisional_gets_session_and_trading_date_and_respects_session_filter():
    out = merge_provisional(confirmed(), provisional(start="2026-12-14 09:40"), CAL, ("regular",))
    assert set(out["session"]) == {"regular"}
    assert out["trading_date"].iloc[-1] == pd.Timestamp("2026-12-14")
    pre_only = provisional(start="2026-12-14 08:00", n=3)
    out2 = merge_provisional(confirmed(), pre_only, CAL, ("regular",))
    assert out2["provisional"].sum() == 0  # 세션 범위 밖의 잠정 봉은 쓰지 않는다


def test_empty_or_none_provisional_returns_confirmed_with_false_flag():
    for p in (None, provisional().iloc[0:0]):
        out = merge_provisional(confirmed(), p, CAL, ("regular",))
        assert len(out) == 10 and not out["provisional"].any()


def test_column_order_matches_confirmed_plus_flag():
    out = merge_provisional(confirmed(), provisional(), CAL, ("regular",))
    assert list(out.columns) == list(confirmed().columns) + ["provisional"]


def test_resample_marks_a_bar_provisional_if_any_minute_is():
    out = merge_provisional(confirmed(10), provisional(start="2026-12-14 09:40", n=10), CAL, ("regular",))
    five = resample_bars(out, 5, [])
    flags = dict(zip([t.strftime("%H:%M") for t in five.index], five["provisional"]))
    assert flags["09:30"] is False or flags["09:30"] == False  # noqa: E712
    assert flags["09:40"] and flags["09:45"]
    assert five["provisional"].dtype == bool
