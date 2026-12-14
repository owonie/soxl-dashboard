import pandas as pd
import pytest
import requests
from alpaca.common.exceptions import APIError

from soxl_dash.core.sessions import make_calendar
from soxl_dash.data.live import refresh_live
from soxl_dash.data.store import Store

from .fakes import FakeSource, settings
from .helpers import T0, minute_bars

NOW = pd.Timestamp("2026-12-14 15:00", tz="UTC")  # 10:00 ET Monday


def api_error(status):
    r = requests.Response()
    r.status_code = status
    r._content = b"{}"
    return APIError("x", requests.HTTPError(response=r))


@pytest.fixture()
def store(tmp_path):
    s = Store(tmp_path)
    s.write_calendar(make_calendar(["2026-12-11", "2026-12-14"]))
    for i, sym in enumerate(("SOXL", "SOXS")):
        s.write_bars(sym, minute_bars("2026-12-14", "04:00", "09:40", seed=i))  # 마지막 저장 봉 14:40Z
    return s


def server(day_to="10:00"):
    out = {}
    for i, sym in enumerate(("SOXL", "SOXS")):
        out[sym] = minute_bars("2026-12-14", "04:00", day_to, seed=i, fetched_at=NOW)
    return out


def test_sip_up_to_16_minutes_ago_is_stored_and_iex_tail_stays_in_memory(store):
    src = FakeSource(bars=server(), iex_bars=server())
    res = refresh_live(src, store, settings(), now=NOW)
    sip_end = NOW - pd.Timedelta(minutes=16)  # 14:44Z
    assert store.last_ts("SOXL") == pd.Timestamp("2026-12-14 14:44", tz="UTC")
    prov = res.provisional["SOXL"]
    assert set(prov["feed"]) == {"iex"} and prov["ts"].min() > sip_end - pd.Timedelta(minutes=1)
    assert prov["ts"].max() == pd.Timestamp("2026-12-14 15:00", tz="UTC")
    assert store.last_ts("SOXL") < prov["ts"].min() or store.last_ts("SOXL") == sip_end
    assert res.error is None and res.rate_limited is False


def test_iex_bars_never_written_to_the_store(store):
    src = FakeSource(bars=server(), iex_bars=server())
    refresh_live(src, store, settings(), now=NOW)
    on_disk = store.load_all_bars_raw("SOXL")
    assert set(on_disk["feed"]) == {"sip"}
    assert on_disk["ts"].max() <= NOW - pd.Timedelta(minutes=16)


def test_at_most_two_alpaca_calls_per_symbol(store):
    src = FakeSource(bars=server(), iex_bars=server())
    refresh_live(src, store, settings(), now=NOW)
    assert src.feed_calls.count("sip") == 2 and src.feed_calls.count("iex") == 2  # 종목 2개 x (SIP 1 + IEX 1)


def test_sip_feed_mode_fetches_everything_as_sip_and_no_provisional(store):
    src = FakeSource(bars=server())
    res = refresh_live(src, store, settings(), now=NOW, live_feed="sip")
    assert set(src.feed_calls) == {"sip"} and len(src.feed_calls) == 2
    assert res.provisional == {} or all(df.empty for df in res.provisional.values())
    assert store.last_ts("SOXL") == pd.Timestamp("2026-12-14 15:00", tz="UTC")


def test_sip_mode_403_falls_back_to_iex_mode_and_says_so(store):
    src = FakeSource(bars=server(), iex_bars=server(), fail_feed={"sip": [api_error(403)]})
    res = refresh_live(src, store, settings(), now=NOW, live_feed="sip")
    assert res.fallback_to_iex is True and "구독" in (res.notice or "")
    assert not res.provisional["SOXL"].empty


def test_403_on_confirmed_range_pulls_the_end_back_one_minute_and_retries(store):
    src = FakeSource(bars=server(), iex_bars=server(), fail_feed={"sip": [api_error(403)]})
    res = refresh_live(src, store, settings(), now=NOW)
    sip_calls = [c for c, f in zip(src.bar_calls, src.feed_calls) if f == "sip"]
    first_end, second_end = sip_calls[0][2], sip_calls[1][2]
    assert first_end - second_end == pd.Timedelta(minutes=1)
    assert res.error is None


def test_429_marks_rate_limited_without_raising(store):
    src = FakeSource(bars=server(), iex_bars=server(), fail_feed={"iex": [api_error(429)]})
    res = refresh_live(src, store, settings(), now=NOW)
    assert res.rate_limited is True and res.error is not None


def test_network_failure_is_recorded_not_raised_and_old_data_kept(store):
    before = store.last_ts("SOXL")
    src = FakeSource(bars=server(), fail_feed={"sip": [requests.exceptions.ConnectionError("down")] * 4})
    res = refresh_live(src, store, settings(), now=NOW)
    assert res.error and "ConnectionError" in res.error and res.error_at == NOW
    assert store.last_ts("SOXL") == before
    assert "down" not in res.error  # 메시지가 아니라 종류만 기록한다


def test_provisional_bar_with_same_time_as_confirmed_is_dropped_in_merge_not_here(store):
    src = FakeSource(bars=server(), iex_bars=server())
    res = refresh_live(src, store, settings(), now=NOW)
    assert res.provisional["SOXL"]["ts"].is_unique


def test_sip_call_skipped_when_stored_data_already_reaches_the_cutoff(store):
    src = FakeSource(bars=server(), iex_bars=server())
    early_now = pd.Timestamp("2026-12-14 14:50", tz="UTC")  # cutoff 14:34 < 저장된 마지막 14:40
    res = refresh_live(src, store, settings(), now=early_now)
    assert "sip" not in src.feed_calls and res.error is None
