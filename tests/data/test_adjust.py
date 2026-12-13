import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest

from soxl_dash.core.sessions import make_calendar
from soxl_dash.data.store import Store

from .helpers import daily_frames

DATES = ["2026-03-03", "2026-03-04", "2026-03-05", "2026-03-06"]


def reverse_split_frames():
    # raw close drops 20x at 2026-03-05 in reverse: price x20 on the split day
    raw_close = [2.00, 2.10, 42.0, 40.0]
    adj_close = [40.0, 42.0, 42.0, 40.0]  # earlier days scaled by 20
    return daily_frames(DATES, raw_close, adj_close)


def test_adj_factor_is_adj_close_over_close(tmp_path):
    s = Store(tmp_path)
    raw, adj = reverse_split_frames()
    s.write_daily("SOXS", raw, adj)
    d = s.load_daily("SOXS", "2026-03-03", "2026-03-06", adjusted=False)
    assert d["adj_factor"].tolist() == pytest.approx([20, 20, 1, 1])
    assert list(d.columns) == ["open", "high", "low", "close", "volume", "adj_close", "adj_factor"]
    assert d.index.name == "date"


def test_adjusted_prices_multiply_and_volume_divides(tmp_path):
    s = Store(tmp_path)
    raw, adj = reverse_split_frames()
    s.write_daily("SOXS", raw, adj)
    d = s.load_daily("SOXS", "2026-03-03", "2026-03-06", adjusted=True)
    assert d["close"].tolist() == pytest.approx([40.0, 42.0, 42.0, 40.0])
    assert d["high"].iloc[0] == pytest.approx(2.00 * 1.01 * 20)
    assert d["volume"].iloc[0] == pytest.approx(1_000_000.0 / 20)
    assert d["volume"].iloc[3] == pytest.approx(1_000_000.0)


def test_adjusted_return_is_continuous_across_reverse_split(tmp_path):
    s = Store(tmp_path)
    raw, adj = reverse_split_frames()
    s.write_daily("SOXS", raw, adj)
    raw_ret = s.load_daily("SOXS", "2026-03-03", "2026-03-06", adjusted=False)["close"].pct_change()
    adj_ret = s.load_daily("SOXS", "2026-03-03", "2026-03-06", adjusted=True)["close"].pct_change()
    assert raw_ret.iloc[2] == pytest.approx(42.0 / 2.10 - 1)  # raw series jumps +1900%
    assert adj_ret.iloc[2] == pytest.approx(0.0)
    assert adj_ret.abs().max() < 0.06


def test_load_daily_date_range_inclusive(tmp_path):
    s = Store(tmp_path)
    raw, adj = reverse_split_frames()
    s.write_daily("SOXS", raw, adj)
    d = s.load_daily("SOXS", "2026-03-04", "2026-03-05", adjusted=False)
    assert [x.strftime("%Y-%m-%d") for x in d.index] == ["2026-03-04", "2026-03-05"]


def test_hash_stored_in_metadata_and_stable(tmp_path):
    s = Store(tmp_path)
    raw, adj = reverse_split_frames()
    r1 = s.write_daily("SOXS", raw, adj)
    assert r1.previous_hash is None and r1.changed_hash is False
    meta = pq.read_schema(tmp_path / "daily" / "symbol=SOXS" / "part.parquet").metadata
    assert meta[b"adj_factor_hash"].decode() == r1.hash
    r2 = s.write_daily("SOXS", raw, adj)
    assert r2.hash == r1.hash and r2.previous_hash == r1.hash and r2.changed_hash is False


def test_hash_changes_when_a_past_factor_changes(tmp_path):
    s = Store(tmp_path)
    raw, adj = reverse_split_frames()
    r1 = s.write_daily("SOXS", raw, adj)
    adj2 = adj.copy()
    adj2.loc[0, "close"] *= 1.001  # a new dividend rescales history slightly
    r2 = s.write_daily("SOXS", raw, adj2)
    assert r2.hash != r1.hash
    assert r2.previous_hash == r1.hash
    assert r2.changed_hash is True


def test_hash_is_per_symbol(tmp_path):
    s = Store(tmp_path)
    raw, adj = reverse_split_frames()
    a = s.write_daily("SOXS", raw, adj)
    raw2, adj2 = daily_frames(DATES, [50, 51, 52, 53])
    b = s.write_daily("SOXL", raw2, adj2)
    assert a.hash != b.hash


def test_daily_without_adjusted_row_gets_nan_factor(tmp_path):
    s = Store(tmp_path)
    raw, adj = reverse_split_frames()
    s.write_daily("SOXS", raw, adj.iloc[:3])  # newest day has no adjustment row yet
    d = s.load_daily("SOXS", "2026-03-03", "2026-03-06", adjusted=False)
    assert np.isnan(d["adj_factor"].iloc[3])


def test_calendar_roundtrip_keeps_early_close(tmp_path):
    s = Store(tmp_path)
    cal = make_calendar(["2026-11-25", "2026-11-27"], early=["2026-11-27"])
    s.write_calendar(cal)
    back = s.load_calendar()
    pd.testing.assert_frame_equal(back, cal)
    assert back["is_early_close"].tolist() == [False, True]


def test_load_calendar_missing_raises_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="calendar"):
        Store(tmp_path).load_calendar()


def test_corporate_actions_roundtrip(tmp_path):
    s = Store(tmp_path)
    ca = pd.DataFrame(
        {
            "symbol": ["SOXS"],
            "type": ["reverse_split"],
            "ex_date": pd.to_datetime(["2026-03-05"]),
            "process_date": pd.to_datetime(["2026-03-05"]),
            "old_rate": [20.0],
            "new_rate": [1.0],
            "raw_json": ['{"symbol": "SOXS"}'],
        }
    )
    s.write_corporate_actions(ca)
    pd.testing.assert_frame_equal(s.load_corporate_actions(), ca)
