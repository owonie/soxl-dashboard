import os

import pandas as pd
import pytest

from soxl_dash.data import store as store_mod
from soxl_dash.data.store import Store

from .helpers import T0, minute_bars

COLUMNS = ["ts", "open", "high", "low", "close", "volume", "trade_count", "vwap", "feed", "fetched_at"]


def read_part(tmp_path, symbol, year):
    return pd.read_parquet(tmp_path / "bars_1m" / f"symbol={symbol}" / f"year={year}" / "part.parquet")


def test_path_and_columns(tmp_path):
    s = Store(tmp_path)
    s.write_bars("SOXL", minute_bars("2026-12-02"))
    df = read_part(tmp_path, "SOXL", 2026)
    assert list(df.columns) == COLUMNS
    assert str(df["ts"].dt.tz) == "UTC"
    assert df["ts"].is_monotonic_increasing


def test_write_result_counts_new_and_changed(tmp_path):
    s = Store(tmp_path)
    bars = minute_bars("2026-12-02")
    r1 = s.write_bars("SOXL", bars)
    assert (r1.new, r1.changed) == (len(bars), 0)

    again = bars.copy()
    again["fetched_at"] = T0 + pd.Timedelta(hours=1)
    again.loc[again.index[:3], "close"] += 0.5  # 3 rows corrected
    extra = minute_bars("2026-12-03")
    r2 = s.write_bars("SOXL", pd.concat([again, extra], ignore_index=True))
    assert r2.new == len(extra)
    assert r2.changed == 3


def test_duplicate_keys_keep_latest_fetched_at(tmp_path):
    s = Store(tmp_path)
    old = minute_bars("2026-12-02", fetched_at=T0)
    new = old.copy()
    new["fetched_at"] = T0 + pd.Timedelta(minutes=5)
    new["close"] = new["close"] + 1.0
    s.write_bars("SOXL", pd.concat([old, new], ignore_index=True))  # duplicates inside one call
    df = read_part(tmp_path, "SOXL", 2026)
    assert len(df) == len(old)
    assert (df["fetched_at"] == T0 + pd.Timedelta(minutes=5)).all()
    assert df["close"].tolist() == pytest.approx(new["close"].tolist())


def test_older_fetch_does_not_overwrite_newer(tmp_path):
    s = Store(tmp_path)
    newer = minute_bars("2026-12-02", fetched_at=T0 + pd.Timedelta(hours=2))
    s.write_bars("SOXL", newer)
    older = newer.copy()
    older["fetched_at"] = T0
    older["close"] += 5
    r = s.write_bars("SOXL", older)
    assert r.changed == 0
    assert read_part(tmp_path, "SOXL", 2026)["close"].tolist() == pytest.approx(newer["close"].tolist())


def test_non_sip_feed_rejected_and_nothing_written(tmp_path):
    s = Store(tmp_path)
    with pytest.raises(ValueError, match="sip"):
        s.write_bars("SOXL", minute_bars("2026-12-02", feed="iex"))
    assert not (tmp_path / "bars_1m").exists()


def test_mixed_feed_rejected(tmp_path):
    s = Store(tmp_path)
    bars = pd.concat([minute_bars("2026-12-02"), minute_bars("2026-12-03", feed="iex")], ignore_index=True)
    with pytest.raises(ValueError):
        s.write_bars("SOXL", bars)


def test_failed_write_keeps_existing_file(tmp_path, monkeypatch):
    s = Store(tmp_path)
    first = minute_bars("2026-12-02")
    s.write_bars("SOXL", first)
    before = read_part(tmp_path, "SOXL", 2026)

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(store_mod.os, "replace", boom)
    with pytest.raises(OSError):
        s.write_bars("SOXL", minute_bars("2026-12-03"))
    monkeypatch.undo()
    after = read_part(tmp_path, "SOXL", 2026)
    pd.testing.assert_frame_equal(before, after)
    leftovers = [p.name for p in (tmp_path / "bars_1m" / "symbol=SOXL" / "year=2026").iterdir()]
    assert leftovers == ["part.parquet"]  # 임시 파일이 남지 않는다


def test_no_fake_bars_for_gaps(tmp_path):
    s = Store(tmp_path)
    bars = minute_bars("2026-12-02")
    gappy = bars.drop(bars.index[10:20]).reset_index(drop=True)
    s.write_bars("SOXL", gappy)
    assert len(read_part(tmp_path, "SOXL", 2026)) == len(gappy)


def test_partition_by_utc_year(tmp_path):
    s = Store(tmp_path)
    # 2026-12-31 ET 19:00 is 2027-01-01 00:00 UTC
    ts = pd.DatetimeIndex(["2026-12-31 18:59", "2026-12-31 19:00"], tz="America/New_York").tz_convert("UTC")
    bars = minute_bars("2026-12-31", "09:30", "09:31")
    bars = bars.iloc[:2].copy()
    bars["ts"] = ts
    s.write_bars("SOXL", bars)
    assert len(read_part(tmp_path, "SOXL", 2026)) == 1
    assert len(read_part(tmp_path, "SOXL", 2027)) == 1


def test_last_ts(tmp_path):
    s = Store(tmp_path)
    assert s.last_ts("SOXL") is None
    bars = minute_bars("2026-12-02")
    s.write_bars("SOXL", bars)
    assert s.last_ts("SOXL") == bars["ts"].max()
    assert s.last_ts("SOXS") is None


def test_symbols_are_separate(tmp_path):
    s = Store(tmp_path)
    s.write_bars("SOXL", minute_bars("2026-12-02"))
    s.write_bars("SOXS", minute_bars("2026-12-02", base=10))
    assert read_part(tmp_path, "SOXS", 2026)["close"].mean() < 20


def test_write_does_not_modify_input(tmp_path):
    s = Store(tmp_path)
    bars = minute_bars("2026-12-02")
    before = bars.copy(deep=True)
    s.write_bars("SOXL", bars)
    pd.testing.assert_frame_equal(bars, before)
