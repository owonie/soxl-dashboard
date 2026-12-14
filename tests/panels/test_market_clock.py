import pandas as pd
import pytest

from soxl_dash.core.sessions import make_calendar
from soxl_dash.panels.market_clock import market_state

CAL = make_calendar(["2026-11-25", "2026-11-27", "2026-11-30", "2026-12-01"], early=["2026-11-27"])


def utc(s):
    return pd.Timestamp(s, tz="UTC")


@pytest.mark.parametrize("now_utc, state", [
    ("2026-11-30 08:59", "closed"),   # 03:59 ET, 프리마켓 시작 1분 전
    ("2026-11-30 09:00", "trading"),  # 04:00 ET
    ("2026-11-30 20:30", "trading"),  # 15:30 ET
    ("2026-12-01 00:59", "trading"),   # 19:59 ET
    ("2026-12-01 01:00", "closed"),   # 20:00 ET
])
def test_regular_day_window_is_0400_to_2000_et(now_utc, state):
    assert market_state(utc(now_utc), CAL).state == state


def test_early_close_day_ends_at_17h_et():
    assert market_state(utc("2026-11-27 21:59"), CAL).state == "trading"  # 16:59 ET
    assert market_state(utc("2026-11-27 22:00"), CAL).state == "closed"   # 17:00 ET


def test_weekend_and_holiday_are_holiday_and_next_open_is_next_trading_day():
    sat = market_state(utc("2026-11-28 15:00"), CAL)  # Saturday
    assert sat.state == "holiday"
    assert sat.next_open == pd.Timestamp("2026-11-30 04:00", tz="America/New_York")
    thanksgiving = market_state(utc("2026-11-26 15:00"), CAL)
    assert thanksgiving.state == "holiday" and thanksgiving.next_open == pd.Timestamp("2026-11-27 04:00", tz="America/New_York")


def test_closed_after_hours_points_to_next_morning_in_kst():
    s = market_state(utc("2026-12-01 01:30"), CAL)  # Monday 20:30 ET
    assert s.state == "closed" and s.next_open == pd.Timestamp("2026-12-01 04:00", tz="America/New_York")
    assert s.label.startswith("장 마감") and "2026-12-01 18:00 KST" in s.label


def test_trading_label_and_beyond_calendar():
    assert market_state(utc("2026-11-30 15:00"), CAL).label == "거래 시간"
    end = market_state(utc("2026-12-05 15:00"), CAL)
    assert end.state == "holiday" and end.next_open is None
