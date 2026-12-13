import json

import pandas as pd
import pytest
import requests

from soxl_dash.data.backfill import BackfillStopped, run_backfill
from soxl_dash.data.store import Store

from .fakes import FakeLimiter, FakeSource, NoSleep, month_bars, settings

NOW = pd.Timestamp("2026-12-13 12:00", tz="UTC")
DAYS = ["2026-09-15", "2026-10-15", "2026-11-16", "2026-12-02"]


def source(**kw):
    return FakeSource(bars={"SOXL": month_bars(0, DAYS), "SOXS": month_bars(100, DAYS)}, **kw)


def run(tmp_path, src, now=NOW, start="2026-09-01", lines=None, **kw):
    out = (lines if lines is not None else []).append
    return run_backfill(src, Store(tmp_path), settings(), start=start, now=now, out=out,
                        sleep=NoSleep(), limiter=kw.pop("limiter", FakeLimiter()), **kw)


def state(tmp_path):
    p = tmp_path / "_state" / "backfill.json"
    return json.loads(p.read_text()) if p.exists() else {"version": 1, "done": {}}


def test_units_are_symbol_month_windows(tmp_path):
    src = source()
    run(tmp_path, src)
    soxl = [(s, e) for sym, s, e in src.bar_calls if sym == "SOXL"]
    assert [s.strftime("%Y-%m-%d %H:%M:%S") for s, _ in soxl] == [
        "2026-09-01 00:00:00", "2026-10-01 00:00:00", "2026-11-01 00:00:00", "2026-12-01 00:00:00"]
    assert soxl[0][1] == pd.Timestamp("2026-09-30 23:59:59", tz="UTC")  # 다음 달 1일 - 1초
    assert soxl[2][1] == pd.Timestamp("2026-11-30 23:59:59", tz="UTC")
    assert soxl[3][1] == NOW - pd.Timedelta(minutes=16)  # 진행 중인 달은 현재 16분 전까지


def test_first_month_starts_at_start_date(tmp_path):
    src = source()
    run(tmp_path, src, start="2026-09-10")
    assert src.bar_calls[0][1] == pd.Timestamp("2026-09-10", tz="UTC")


def test_only_complete_months_are_recorded(tmp_path):
    run(tmp_path, source())
    done = state(tmp_path)
    assert done["version"] == 1
    assert done["done"]["SOXL"] == ["2026-09", "2026-10", "2026-11"]
    assert done["done"]["SOXS"] == ["2026-09", "2026-10", "2026-11"]


@pytest.mark.parametrize("minutes_after, recorded", [(15, False), (16, False), (17, True)])
def test_completion_boundary_is_more_than_16_minutes_after_month_end(tmp_path, minutes_after, recorded):
    now = pd.Timestamp("2026-11-30 23:59:59", tz="UTC") + pd.Timedelta(minutes=minutes_after)
    run(tmp_path, source(), now=now, start="2026-11-01")
    done = state(tmp_path)["done"].get("SOXL", [])
    assert ("2026-11" in done) is recorded


def test_resume_skips_finished_units(tmp_path):
    first = source(fail_plan={("SOXL", "2026-11"): [ValueError("fatal")] })
    with pytest.raises(BackfillStopped):
        run(tmp_path, first)
    assert state(tmp_path)["done"]["SOXL"] == ["2026-09", "2026-10"]
    second = source()
    run(tmp_path, second)
    soxl_months = [f"{s:%Y-%m}" for sym, s, _ in second.bar_calls if sym == "SOXL"]
    assert soxl_months == ["2026-11", "2026-12"]
    assert state(tmp_path)["done"]["SOXL"] == ["2026-09", "2026-10", "2026-11"]


def test_in_progress_month_is_fetched_again_next_run(tmp_path):
    run(tmp_path, source())
    src2 = source()
    run(tmp_path, src2)
    assert [f"{s:%Y-%m}" for sym, s, _ in src2.bar_calls if sym == "SOXL"] == ["2026-12"]


def test_exhausted_retries_stop_and_name_the_unit(tmp_path):
    boom = requests.exceptions.ConnectionError("down")
    src = source(fail_plan={("SOXS", "2026-10"): [boom] * 6})
    with pytest.raises(BackfillStopped) as ei:
        run(tmp_path, src)
    msg = str(ei.value)
    assert "SOXS" in msg and "2026-10" in msg
    assert state(tmp_path)["done"]["SOXS"] == ["2026-09"]
    assert state(tmp_path)["done"]["SOXL"] == ["2026-09", "2026-10", "2026-11"]  # SOXL 은 끝까지 갔다


def test_transient_error_is_retried_and_succeeds(tmp_path):
    src = source(fail_plan={("SOXL", "2026-10"): [requests.exceptions.Timeout()] * 2})
    sleeper = NoSleep()
    run_backfill(src, Store(tmp_path), settings(), start="2026-09-01", now=NOW, out=lambda s: None,
                 sleep=sleeper, limiter=FakeLimiter())
    assert sleeper.calls == [1.0, 2.0]
    assert state(tmp_path)["done"]["SOXL"] == ["2026-09", "2026-10", "2026-11"]


def test_bars_are_stored_and_progress_lines_printed(tmp_path):
    lines: list[str] = []
    src = source()
    run(tmp_path, src, lines=lines)
    store = Store(tmp_path)
    assert store.last_ts("SOXL") == src.bars["SOXL"]["ts"].max()
    unit_lines = [l for l in lines if l.startswith("SOXL 2026-09")]
    assert len(unit_lines) == 1
    assert "6" in unit_lines[0] and "2026-09-15" in unit_lines[0]  # 행 수와 마지막 봉 시각


def test_empty_complete_month_is_still_recorded(tmp_path):
    src = FakeSource(bars={})
    run(tmp_path, src, start="2026-10-01")
    assert state(tmp_path)["done"]["SOXL"] == ["2026-10", "2026-11"]


def test_rate_limiter_used_per_unit_with_row_estimate(tmp_path):
    lim = FakeLimiter()
    run(tmp_path, source(), limiter=lim)
    assert lim.waits >= 8 and len(lim.recorded) >= 8
    assert set(lim.recorded[:8]) == {1}


def test_reference_data_written(tmp_path):
    src = source()
    run(tmp_path, src)
    store = Store(tmp_path)
    assert len(store.load_calendar()) == 3
    assert not store.load_daily("SOXL", "2026-01-01", "2026-12-31").empty
    assert ("SOXL", "raw") in src.daily_calls and ("SOXS", "all") in src.daily_calls
    assert src.calendar_calls[0] == ("2016-01-01", "2027-12-31")
    assert src.corporate_calls[0][0] == ("SOXL", "SOXS")


def test_state_file_has_no_temp_leftovers(tmp_path):
    run(tmp_path, source())
    assert [p.name for p in (tmp_path / "_state").iterdir()] == ["backfill.json"]
