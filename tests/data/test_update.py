import pandas as pd
import pytest

from soxl_dash.core.sessions import make_calendar
from soxl_dash.data.store import Store
from soxl_dash.data.update import UpdateError, run_update

from .fakes import FakeLimiter, FakeSource, NoSleep, settings
from .helpers import T0, daily_frames, minute_bars

CAL_DAYS = ["2026-11-20", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"]
NOW = pd.Timestamp("2026-12-03 15:00", tz="UTC")  # 10:00 ET on 12-03


def bars(day, start="09:30", end="09:34", seed=0, close_shift=0.0, fetched=T0):
    df = minute_bars(day, start, end, seed=seed, fetched_at=fetched)
    df["close"] += close_shift
    return df


@pytest.fixture()
def store(tmp_path):
    s = Store(tmp_path)
    s.write_calendar(make_calendar(CAL_DAYS))
    for i, d in enumerate(["2026-11-30", "2026-12-01", "2026-12-02"]):
        s.write_bars("SOXL", bars(d, seed=i))
        s.write_bars("SOXS", bars(d, seed=50 + i))
    return s


def run(store, src, now=NOW, lines=None):
    return run_update(src, store, settings(), now=now, out=(lines if lines is not None else []).append,
                      sleep=NoSleep(), limiter=FakeLimiter())


def server(seed_shift=0.0, days=("2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"), fetched=None):
    fetched = fetched or T0 + pd.Timedelta(days=1)
    def frame(base):
        return pd.concat([bars(d, seed=i, close_shift=seed_shift, fetched=fetched) for i, d in enumerate(days)],
                         ignore_index=True)
    return {"SOXL": frame(0), "SOXS": frame(50)}


def test_refetch_starts_three_trading_days_back_at_prior_evening(store):
    src = FakeSource(bars=server())
    run(store, src)
    sym, start, end = src.bar_calls[0]
    # 최근 3거래일 = 12-01, 12-02, 12-03 -> 12-01 의 전날 20:00 ET = 11-30 20:00 ET = 12-01 01:00 UTC
    assert start == pd.Timestamp("2026-12-01 01:00", tz="UTC")
    assert end == NOW - pd.Timedelta(minutes=16)


def test_new_and_changed_rows_reported(store):
    src = FakeSource(bars=server(seed_shift=0.25))  # server values differ -> overwrites in the window
    res = run(store, src)
    soxl = res["SOXL"]
    assert soxl.new == 5  # 12-03 은 새 날
    assert soxl.changed == 10  # 12-01, 12-02 의 5분봉 5개씩. 11-30 은 창 밖
    assert store.last_ts("SOXL") == pd.Timestamp("2026-12-03 14:34", tz="UTC")


def test_unchanged_refetch_reports_zero_changes(store):
    # 서버가 저장된 것과 같은 값을 준다
    same = {"SOXL": pd.concat([bars(d, seed=i, fetched=T0 + pd.Timedelta(days=1))
                               for i, d in enumerate(["2026-12-01", "2026-12-02"], start=1)], ignore_index=True)}
    res = run(store, FakeSource(bars=same))
    assert res["SOXL"].changed == 0 and res["SOXL"].new == 0


def test_bars_missing_from_server_are_not_deleted(store):
    before = len(store.load_bars("SOXL", "2026-12-01", "2026-12-02", sessions=("regular",)))
    src = FakeSource(bars={"SOXL": pd.DataFrame(), "SOXS": pd.DataFrame()})
    run(store, src)
    assert len(store.load_bars("SOXL", "2026-12-01", "2026-12-02", sessions=("regular",))) == before


def test_start_is_last_ts_when_older_than_refetch_window(tmp_path):
    s = Store(tmp_path)
    s.write_calendar(make_calendar(CAL_DAYS))
    s.write_bars("SOXL", bars("2026-11-20"))
    s.write_bars("SOXS", bars("2026-11-20", seed=5))
    src = FakeSource(bars={})
    run(s, src)
    assert src.bar_calls[0][1] == pd.Timestamp("2026-11-20 14:34", tz="UTC")


def test_gap_over_30_days_uses_month_units(tmp_path):
    s = Store(tmp_path)
    s.write_calendar(make_calendar(CAL_DAYS))
    s.write_bars("SOXL", bars("2026-10-01"))
    s.write_bars("SOXS", bars("2026-10-01", seed=5))
    src = FakeSource(bars={})
    run(s, src)
    soxl = [(st, en) for sym, st, en in src.bar_calls if sym == "SOXL"]
    assert [f"{st:%Y-%m}" for st, _ in soxl] == ["2026-10", "2026-11", "2026-12"]
    assert soxl[1][1] == pd.Timestamp("2026-11-30 23:59:59", tz="UTC")


def test_missing_history_asks_for_backfill(tmp_path):
    s = Store(tmp_path)
    s.write_calendar(make_calendar(CAL_DAYS))
    with pytest.raises(UpdateError, match="backfill"):
        run(s, FakeSource())


def test_summary_lines_per_symbol(store):
    lines: list[str] = []
    run(store, FakeSource(bars=server()), lines=lines)
    soxl = [l for l in lines if l.startswith("SOXL ") and "새 행" in l]
    assert len(soxl) == 1
    assert "바뀐 행" in soxl[0] and "2026-12-03 14:34" in soxl[0]


def test_reference_data_refreshed_and_hash_change_reported(store):
    calls = {"n": 0}

    def daily(symbol, adjustment):
        raw, adj = daily_frames(["2026-12-01", "2026-12-02"], [50.0, 51.0],
                                [50.0 * (1 + calls["n"] * 0.01), 51.0])
        return raw if adjustment == "raw" else adj

    src = FakeSource(bars={}, daily=daily)
    run(store, src)
    calls["n"] = 1
    lines: list[str] = []
    run(store, src, lines=lines)
    assert any("해시 변경" in l and l.startswith("SOXL") for l in lines)
    assert src.calendar_calls and src.corporate_calls
