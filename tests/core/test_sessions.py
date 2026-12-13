import numpy as np
import pandas as pd
import pytest

import algorithms_reference as ar
from soxl_dash.core.sessions import assign_sessions, assign_trading_date, make_calendar

ET = "America/New_York"


def day_index(day: str, start="00:00", end="23:59") -> pd.DatetimeIndex:
    return pd.date_range(f"{day} {start}", f"{day} {end}", freq="1min", tz=ET)


# 2026-12-07 Mon .. 2026-12-11 Fri normal, 2026-11-27 (Fri after Thanksgiving) is an early close.
CAL = make_calendar(
    ["2026-11-25", "2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-04", "2026-12-07", "2026-12-08"],
    early=["2026-11-27"],
)


# ---- sessions --------------------------------------------------------------

def test_normal_day_matches_reference():
    idx = day_index("2026-12-02")
    assert list(assign_sessions(idx, CAL)) == list(ar.session_labels(idx))


def test_early_close_day_matches_reference_with_17h_after_end():
    idx = day_index("2026-11-27")
    expect = ar.session_labels(idx, regular_close_min=13 * 60, after_end_min=17 * 60)
    assert list(assign_sessions(idx, CAL)) == list(expect)


def test_early_close_boundaries():
    idx = pd.DatetimeIndex(
        [f"2026-11-27 {t}" for t in ("09:29", "09:30", "12:59", "13:00", "16:59", "17:00", "19:59", "20:00")],
        tz=ET,
    )
    assert list(assign_sessions(idx, CAL)) == [
        "pre", "regular", "regular", "after", "after", "overnight", "overnight", "overnight",
    ]


def test_dates_missing_from_calendar_are_overnight():
    # 2026-12-05 is a Saturday, 2026-12-03 is a weekday missing from this calendar.
    for day in ("2026-12-05", "2026-12-03"):
        idx = day_index(day, "04:00", "19:59")
        assert set(assign_sessions(idx, CAL)) == {"overnight"}


def test_returns_numpy_array_of_str():
    out = assign_sessions(day_index("2026-12-02", "09:30", "09:32"), CAL)
    assert isinstance(out, np.ndarray) and list(out) == ["regular"] * 3


# ---- trading date ----------------------------------------------------------

def td(ts: str) -> str:
    idx = pd.DatetimeIndex([ts], tz=ET)
    out = assign_trading_date(idx, CAL["date"])
    v = out.iloc[0]
    return "NaT" if pd.isna(v) else v.strftime("%Y-%m-%d")


@pytest.mark.parametrize(
    "ts, expected",
    [
        ("2026-11-30 21:00", "2026-12-01"),  # Mon night -> Tue
        ("2026-12-01 02:00", "2026-12-01"),  # Tue early morning -> same Tue
        ("2026-12-01 00:00", "2026-12-01"),
        ("2026-12-01 04:00", "2026-12-01"),
        ("2026-12-01 19:59", "2026-12-01"),
        ("2026-12-01 20:00", "2026-12-02"),  # 20:00 starts the next trading day
        ("2026-12-04 21:00", "2026-12-07"),  # Fri night -> Mon
        ("2026-12-05 12:00", "2026-12-07"),  # Saturday -> Mon
        ("2026-12-06 21:00", "2026-12-07"),  # Sunday night -> Mon
        ("2026-12-02 21:00", "2026-12-04"),  # Wed night, Thu missing -> Fri
        ("2026-12-03 10:00", "2026-12-04"),  # non-trading weekday -> next trading day
        ("2026-12-07 00:00", "2026-12-07"),
        ("2026-12-07 21:00", "2026-12-08"),
        ("2026-12-08 21:00", "NaT"),  # beyond the calendar
        ("2026-11-26 02:00", "2026-11-27"),  # holiday early morning -> next trading day
        ("2026-11-25 21:00", "2026-11-27"),
    ],
)
def test_trading_date_rule(ts, expected):
    assert td(ts) == expected


def test_monday_21h_and_tuesday_02h_are_same_trading_date():
    assert td("2026-11-30 21:00") == td("2026-12-01 02:00")


def test_trading_date_vectorised_matches_scalar():
    idx = pd.date_range("2026-11-29 18:00", "2026-12-02 03:00", freq="37min", tz=ET)
    vec = assign_trading_date(idx, CAL["date"])
    scalar = [td(str(t.tz_localize(None))) for t in idx]
    assert [("NaT" if pd.isna(v) else v.strftime("%Y-%m-%d")) for v in vec] == scalar
    assert list(vec.index) == list(idx)


# ---- daylight saving -------------------------------------------------------

DST_CAL = make_calendar(
    ["2026-03-06", "2026-03-09", "2026-03-10", "2026-10-30", "2026-11-02", "2026-11-03"]
)


@pytest.mark.parametrize(
    "utc_first_regular, day",
    [
        ("2026-03-06 14:30", "2026-03-06"),  # EST (UTC-5)
        ("2026-03-09 13:30", "2026-03-09"),  # EDT after the switch on 2026-03-08 (UTC-4)
        ("2026-10-30 13:30", "2026-10-30"),  # EDT
        ("2026-11-02 14:30", "2026-11-02"),  # EST after the switch on 2026-11-01
    ],
)
def test_regular_open_is_0930_et_across_dst(utc_first_regular, day):
    start = pd.Timestamp(utc_first_regular, tz="UTC")
    idx = pd.DatetimeIndex([start - pd.Timedelta(minutes=1), start]).tz_convert(ET)
    assert idx[1].strftime("%H:%M") == "09:30"
    assert list(assign_sessions(idx, DST_CAL)) == ["pre", "regular"]
    assert assign_trading_date(idx, DST_CAL["date"]).iloc[1].strftime("%Y-%m-%d") == day


# ---- make_calendar ---------------------------------------------------------

def test_make_calendar_columns_and_close_times():
    cal = make_calendar(["2026-11-25", "2026-11-27"], early=["2026-11-27"])
    assert list(cal.columns) == ["date", "open_utc", "close_utc", "is_early_close"]
    assert list(cal["is_early_close"]) == [False, True]
    assert cal["close_utc"].iloc[0] == pd.Timestamp("2026-11-25 16:00", tz=ET).tz_convert("UTC")
    assert cal["close_utc"].iloc[1] == pd.Timestamp("2026-11-27 13:00", tz=ET).tz_convert("UTC")
