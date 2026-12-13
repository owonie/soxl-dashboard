import time
import warnings

import pandas as pd
import pytest

from soxl_dash.core.resample import resample_bars
from soxl_dash.core.sessions import make_calendar
from soxl_dash.data.store import Store

from .helpers import daily_frames, minute_bars

ET = "America/New_York"
DAYS = ["2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"]
COLUMNS = ["open", "high", "low", "close", "volume", "vwap", "trade_count", "trading_date", "session"]


@pytest.fixture()
def store(tmp_path):
    s = Store(tmp_path)
    s.write_calendar(make_calendar(DAYS, early=["2026-11-27"]))
    for i, day in enumerate(DAYS):
        s.write_bars("SOXL", minute_bars(day, "04:00", "19:59", seed=i))
    # overnight bars: Mon 21:00 ET (belongs to Tue 12-01) and Tue 02:00 ET
    s.write_bars("SOXL", minute_bars("2026-11-30", "21:00", "21:01", seed=9))
    s.write_bars("SOXL", minute_bars("2026-12-01", "02:00", "02:01", seed=10))
    raw, adj = daily_frames(DAYS, [50, 50, 50, 50, 50], [50, 50, 100, 50, 50])  # factor 2 on 12-01
    s.write_daily("SOXL", raw, adj)
    return s


def test_index_and_columns(store):
    df = store.load_bars("SOXL", "2026-11-30", "2026-11-30", sessions=("regular",), adjusted=False)
    assert str(df.index.tz) == ET
    assert list(df.columns) == COLUMNS
    assert df.index.is_monotonic_increasing


def test_regular_session_has_390_minutes_and_early_close_210(store):
    normal = store.load_bars("SOXL", "2026-11-30", "2026-11-30", sessions=("regular",), adjusted=False)
    early = store.load_bars("SOXL", "2026-11-27", "2026-11-27", sessions=("regular",), adjusted=False)
    assert len(normal) == 390
    assert len(early) == 210
    assert early.index[-1].strftime("%H:%M") == "12:59"


def test_session_filter(store):
    df = store.load_bars("SOXL", "2026-11-30", "2026-11-30", sessions=("pre", "after"), adjusted=False)
    assert set(df["session"]) == {"pre", "after"}
    df = store.load_bars("SOXL", "2026-11-30", "2026-11-30", sessions=("overnight",), adjusted=False)
    assert [t.strftime("%H:%M") for t in df.index] == ["21:00", "21:01"]


def test_overnight_bar_belongs_to_next_trading_date(store):
    df = store.load_bars("SOXL", "2026-11-30", "2026-12-01", sessions=("overnight",), adjusted=False)
    assert {t.strftime("%Y-%m-%d") for t in df["trading_date"]} == {"2026-12-01"}


def test_default_sessions_exclude_overnight(store):
    df = store.load_bars("SOXL", "2026-11-30", "2026-12-01")
    assert "overnight" not in set(df["session"])


def test_adjusted_uses_trading_date_factor(store):
    raw = store.load_bars("SOXL", "2026-11-30", "2026-12-01", sessions=("regular", "overnight"), adjusted=False)
    adj = store.load_bars("SOXL", "2026-11-30", "2026-12-01", sessions=("regular", "overnight"), adjusted=True)
    factor = (adj["close"] / raw["close"]).round(9)
    on_1201 = adj["trading_date"] == pd.Timestamp("2026-12-01")
    assert (factor[on_1201] == 2.0).all()
    assert (factor[~on_1201] == 1.0).all()
    assert (adj["volume"][on_1201] == raw["volume"][on_1201] / 2).all()
    assert (adj["vwap"][on_1201] == raw["vwap"][on_1201] * 2).all()
    assert (adj["trade_count"] == raw["trade_count"]).all()


def test_missing_factor_gives_nan_and_one_warning(store):
    # 12-03 has bars but its daily row is removed
    raw, adj = daily_frames(DAYS[:4], [50] * 4)
    store.write_daily("SOXL", raw, adj)
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        df = store.load_bars("SOXL", "2026-12-03", "2026-12-03", sessions=("regular",), adjusted=True)
    assert df["close"].isna().all()
    assert len([x for x in w if "adj_factor" in str(x.message)]) == 1


def test_minutes_matches_resample_of_one_minute(store):
    one = store.load_bars("SOXL", "2026-11-27", "2026-12-01", sessions=("pre", "regular", "after"), adjusted=False)
    five = store.load_bars("SOXL", "2026-11-27", "2026-12-01", sessions=("pre", "regular", "after"),
                           adjusted=False, minutes=5)
    expected = resample_bars(one, 5, pd.DatetimeIndex(["2026-11-27"]))
    pd.testing.assert_frame_equal(five, expected, check_freq=False)
    assert len(five) < len(one)


def test_date_range_is_inclusive_on_et_dates(store):
    df = store.load_bars("SOXL", "2026-11-30", "2026-12-01", sessions=("pre", "regular", "after", "overnight"),
                         adjusted=False)
    dates = sorted({t.strftime("%Y-%m-%d") for t in df.index})
    assert dates == ["2026-11-30", "2026-12-01"]


def test_no_sealed_range_restriction(store):
    # 2026 is the sealed year, load_bars must still return it (requirement 7.5)
    df = store.load_bars("SOXL", "2026-12-01", "2026-12-03", sessions=("regular",), adjusted=False)
    assert len(df) == 3 * 390


def test_empty_range_returns_empty_frame_with_columns(store):
    df = store.load_bars("SOXL", "2026-01-05", "2026-01-06", sessions=("regular",), adjusted=False)
    assert df.empty and list(df.columns) == COLUMNS


def test_unknown_symbol_returns_empty(store):
    df = store.load_bars("SOXS", "2026-11-30", "2026-11-30", sessions=("regular",), adjusted=False)
    assert df.empty


def test_five_trading_days_read_under_half_second(store):
    store.load_bars("SOXL", "2026-11-27", "2026-12-03", adjusted=False)  # warm-up
    t = time.perf_counter()
    df = store.load_bars("SOXL", "2026-11-27", "2026-12-03", sessions=("pre", "regular", "after"), adjusted=True)
    elapsed = time.perf_counter() - t
    assert len(df) > 4000
    assert elapsed < 0.5, f"{elapsed:.3f}s"


# ---- 워밍업 읽기 -------------------------------------------------------------------

def test_warmup_loads_earlier_days_until_enough_bars(store):
    bars, start = store.load_bars_with_warmup("SOXL", "2026-12-02", "2026-12-03", sessions=("regular",),
                                              adjusted=False, minutes=1, warmup=500)
    assert start == pd.Timestamp("2026-12-02 00:00", tz=ET)
    before = bars[bars.index < start]
    assert len(before) >= 500
    assert len(before) == 990  # 5거래일 묶음으로 거슬러 읽는다. 가진 자료는 3거래일(210+390+390)뿐이다
    assert bars.index.is_monotonic_increasing
    assert bars.index[-1].strftime("%Y-%m-%d") == "2026-12-03"


def test_warmup_zero_is_plain_load(store):
    bars, start = store.load_bars_with_warmup("SOXL", "2026-12-02", "2026-12-02", sessions=("regular",),
                                              adjusted=False, minutes=1, warmup=0)
    assert len(bars) == 390 and (bars.index >= start).all()


def test_warmup_stops_at_start_of_history(store):
    bars, start = store.load_bars_with_warmup("SOXL", "2026-11-30", "2026-11-30", sessions=("regular",),
                                              adjusted=False, minutes=1, warmup=100_000)
    assert bars.index[0].strftime("%Y-%m-%d") == "2026-11-27"  # 가진 자료의 처음까지만
