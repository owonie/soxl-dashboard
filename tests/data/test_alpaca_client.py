"""alpaca-py 0.45.0 의 동작을 고정하는 계약 테스트와 변환 테스트. 네트워크를 쓰지 않는다."""
import json
import time

import pandas as pd
import pytest
import requests
from alpaca.common.exceptions import APIError

from soxl_dash.config import Credentials
from soxl_dash.data import alpaca_client as ac
from soxl_dash.data.alpaca_client import AlpacaSource, classify
from soxl_dash.data.retry import RetryDecision

NOW = pd.Timestamp("2026-12-14 15:00", tz="UTC")


def val(x):
    return getattr(x, "value", x)


def bar(t, o=10.0, h=10.5, low=9.5, c=10.2, v=1000, n=5, vw=10.1):
    return {"t": t, "o": o, "h": h, "l": low, "c": c, "v": v, "n": n, "vw": vw}


class FakeHttp:
    """requests.Session.request 대역. 요청을 기록하고 준비한 응답을 차례로 돌려준다."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls: list[tuple[str, str, dict]] = []

    def __call__(self, session, method, url, **kw):
        snap = dict(kw)
        if isinstance(snap.get("params"), dict):
            snap["params"] = dict(snap["params"])  # SDK 가 같은 dict 를 페이지마다 고쳐 쓴다
        self.calls.append((method, url, snap))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        status, body, headers = (item + ({},))[:3] if len(item) == 2 else item
        r = requests.Response()
        r.status_code = status
        r._content = json.dumps(body).encode()
        r.headers.update(headers)
        r.url = url
        return r


@pytest.fixture()
def http(monkeypatch):
    def install(responses):
        fake = FakeHttp(responses)
        monkeypatch.setattr(requests.Session, "request", lambda self, m, u, **kw: fake(self, m, u, **kw))
        return fake

    monkeypatch.setattr(time, "sleep", lambda s: None)  # SDK 의 3초 대기를 건너뛴다
    return install


@pytest.fixture()
def source():
    return AlpacaSource(Credentials("kid", "secret"), sip_delay_minutes=16, clock=lambda: NOW)


def bars_page(symbol, rows, token=None):
    return (200, {"bars": {symbol: rows}, "next_page_token": token})


# ---- 계약: 페이지, 재시도, 오류 -------------------------------------------------

def test_sdk_follows_next_page_token_across_two_pages(http, source):
    fake = http([
        bars_page("SOXL", [bar("2026-12-01T14:30:00Z"), bar("2026-12-01T14:31:00Z")], token="tok1"),
        bars_page("SOXL", [bar("2026-12-01T14:32:00Z")]),
    ])
    df = source.fetch_bars("SOXL", pd.Timestamp("2026-12-01", tz="UTC"), pd.Timestamp("2026-12-02", tz="UTC"))
    assert len(df) == 3
    assert len(fake.calls) == 2
    assert fake.calls[0][2]["params"].get("page_token") is None
    assert fake.calls[1][2]["params"]["page_token"] == "tok1"
    assert fake.calls[0][2]["params"]["limit"] == 10000  # SDK 가 스스로 정한다


def test_request_params_are_sip_raw_asc_one_minute(http, source):
    fake = http([bars_page("SOXL", [bar("2026-12-01T14:30:00Z")])])
    source.fetch_bars("SOXL", pd.Timestamp("2026-12-01", tz="UTC"), pd.Timestamp("2026-12-02", tz="UTC"))
    p = fake.calls[0][2]["params"]
    assert val(p["feed"]) == "sip" and val(p["adjustment"]) == "raw" and val(p["timeframe"]) == "1Min"
    assert val(p["sort"]) == "asc" and p["symbols"] == "SOXL"
    assert fake.calls[0][2]["headers"]["APCA-API-KEY-ID"] == "kid"


def test_429_makes_four_requests_then_api_error_with_headers(http, source):
    reset = {"X-RateLimit-Reset": "1800000000"}
    fake = http([(429, {"message": "too many"}, reset)] * 4)
    with pytest.raises(APIError) as ei:
        source.fetch_bars("SOXL", pd.Timestamp("2026-12-01", tz="UTC"), pd.Timestamp("2026-12-02", tz="UTC"))
    assert len(fake.calls) == 4
    assert ei.value.status_code == 429
    assert ei.value.response.headers["X-RateLimit-Reset"] == "1800000000"


def test_500_is_a_single_request_then_api_error(http, source):
    fake = http([(500, {"message": "boom"})])
    with pytest.raises(APIError) as ei:
        source.fetch_bars("SOXL", pd.Timestamp("2026-12-01", tz="UTC"), pd.Timestamp("2026-12-02", tz="UTC"))
    assert len(fake.calls) == 1 and ei.value.status_code == 500


def test_connection_error_is_not_wrapped_by_sdk(http, source):
    http([requests.exceptions.ConnectionError("down")])
    with pytest.raises(requests.exceptions.ConnectionError):
        source.fetch_bars("SOXL", pd.Timestamp("2026-12-01", tz="UTC"), pd.Timestamp("2026-12-02", tz="UTC"))


# ---- classify -------------------------------------------------------------------

def api_error(status, headers=None):
    r = requests.Response()
    r.status_code = status
    r._content = b'{"message":"x"}'
    if headers:
        r.headers.update(headers)
    return APIError("x", requests.HTTPError(response=r))


def test_classify_429_uses_reset_header(monkeypatch):
    monkeypatch.setattr(ac.time, "time", lambda: 1_800_000_000.0)
    d = classify(api_error(429, {"X-RateLimit-Reset": "1800000020"}))
    assert d == RetryDecision("rate_limit", 20.0)


def test_classify_429_without_header_has_no_wait():
    assert classify(api_error(429)) == RetryDecision("rate_limit", None)


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_classify_5xx_is_transient(status):
    assert classify(api_error(status)).kind == "transient"


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_classify_other_4xx_is_fatal(status):
    assert classify(api_error(status)).kind == "fatal"


@pytest.mark.parametrize("exc", [requests.exceptions.ConnectionError(), requests.exceptions.Timeout(),
                                 requests.exceptions.ChunkedEncodingError()])
def test_classify_network_errors_are_transient(exc):
    assert classify(exc).kind == "transient"


def test_classify_unknown_exception_is_fatal():
    assert classify(ValueError("bug")).kind == "fatal"


def test_classify_does_not_parse_error_body():
    r = requests.Response()
    r.status_code = 500
    r._content = b"<html>not json</html>"
    assert classify(APIError("<html>", requests.HTTPError(response=r))).kind == "transient"


# ---- 변환 -----------------------------------------------------------------------

def test_bars_converted_to_store_schema(http, source):
    http([bars_page("SOXL", [bar("2026-12-01T14:30:00Z", o=1, h=2, low=0.5, c=1.5, v=7, n=3, vw=1.2)])])
    df = source.fetch_bars("SOXL", pd.Timestamp("2026-12-01", tz="UTC"), pd.Timestamp("2026-12-02", tz="UTC"))
    assert list(df.columns) == ["ts", "open", "high", "low", "close", "volume", "trade_count", "vwap", "feed", "fetched_at"]
    row = df.iloc[0]
    assert row["ts"] == pd.Timestamp("2026-12-01 14:30", tz="UTC")
    assert (row["open"], row["high"], row["low"], row["close"], row["volume"], row["trade_count"], row["vwap"]) == (
        1, 2, 0.5, 1.5, 7, 3, 1.2)
    assert row["feed"] == "sip" and row["fetched_at"] == NOW


def test_empty_bars_response_gives_empty_frame_with_columns(http, source):
    http([(200, {"bars": {}, "next_page_token": None})])
    df = source.fetch_bars("SOXL", pd.Timestamp("2026-12-01", tz="UTC"), pd.Timestamp("2026-12-02", tz="UTC"))
    assert df.empty and "ts" in df.columns


def test_end_is_cut_to_now_minus_16_minutes(http, source):
    fake = http([bars_page("SOXL", [])])
    source.fetch_bars("SOXL", pd.Timestamp("2026-12-14", tz="UTC"), pd.Timestamp("2026-12-20", tz="UTC"))
    assert fake.calls[0][2]["params"]["end"].startswith("2026-12-14T14:44:00")


def test_daily_date_is_et_date(http, source):
    # Alpaca daily bars are stamped 05:00 UTC (EST) / 04:00 UTC (EDT) of the ET date.
    http([(200, {"bars": {"SOXL": [bar("2026-12-01T05:00:00Z"), bar("2026-07-15T04:00:00Z")]}, "next_page_token": None})])
    df = source.fetch_daily("SOXL", "raw", "2016-01-01")
    assert [d.strftime("%Y-%m-%d") for d in df["date"]] == ["2026-12-01", "2026-07-15"]
    assert list(df.columns) == ["date", "open", "high", "low", "close", "volume"]


def test_daily_requests_use_adjustment_and_1day(http, source):
    fake = http([(200, {"bars": {"SOXL": []}, "next_page_token": None})] * 2)
    source.fetch_daily("SOXL", "raw", "2016-01-01")
    source.fetch_daily("SOXL", "all", "2016-01-01")
    assert [val(c[2]["params"]["adjustment"]) for c in fake.calls] == ["raw", "all"]
    assert val(fake.calls[0][2]["params"]["timeframe"]) == "1Day"


def test_calendar_interpreted_as_et_and_early_close_flag(http, source):
    http([(200, [
        {"date": "2026-11-25", "open": "09:30", "close": "16:00", "session_open": "0400", "session_close": "2000"},
        {"date": "2026-11-27", "open": "09:30", "close": "13:00", "session_open": "0400", "session_close": "1700"},
    ])])
    cal = source.fetch_calendar("2026-11-01", "2026-11-30")
    assert cal["is_early_close"].tolist() == [False, True]
    assert cal["open_utc"].iloc[0] == pd.Timestamp("2026-11-25 14:30", tz="UTC")  # 09:30 EST
    assert cal["close_utc"].iloc[1] == pd.Timestamp("2026-11-27 18:00", tz="UTC")  # 13:00 EST
    assert list(cal.columns) == ["date", "open_utc", "close_utc", "is_early_close"]


def test_corporate_actions_flattened_with_singular_type(http, source):
    http([(200, {"corporate_actions": {
        "reverse_splits": [{"id": "00000000-0000-0000-0000-000000000001", "symbol": "SOXS", "old_cusip": "a", "new_cusip": "b", "new_rate": 1, "old_rate": 20,
                            "process_date": "2026-03-05", "ex_date": "2026-03-05"}],
        "cash_dividends": [{"id": "00000000-0000-0000-0000-000000000002", "symbol": "SOXL", "cusip": "c", "rate": 0.1, "foreign": False, "special": False,
                            "process_date": "2026-03-20", "ex_date": "2026-03-19"}],
    }, "next_page_token": None})])
    ca = source.fetch_corporate_actions(["SOXL", "SOXS"], "2016-01-01")
    assert list(ca.columns) == ["symbol", "type", "ex_date", "process_date", "old_rate", "new_rate", "raw_json"]
    rs = ca[ca["type"] == "reverse_split"].iloc[0]
    assert rs["symbol"] == "SOXS" and rs["old_rate"] == 20 and rs["new_rate"] == 1
    assert rs["ex_date"] == pd.Timestamp("2026-03-05")
    assert json.loads(rs["raw_json"])["symbol"] == "SOXS"
    assert set(ca["type"]) == {"reverse_split", "cash_dividend"}
    assert ca[ca["type"] == "cash_dividend"]["old_rate"].isna().all()


def test_corporate_actions_refuses_possibly_truncated_result(http, source):
    rows = [{"id": "00000000-0000-0000-0000-000000000003", "symbol": "SOXL", "cusip": "c", "rate": 0.1, "foreign": False, "special": False,
             "process_date": "2026-03-20", "ex_date": "2026-03-19"}] * 1000
    http([(200, {"corporate_actions": {"cash_dividends": rows}, "next_page_token": None})])
    with pytest.raises(RuntimeError, match="1000"):
        source.fetch_corporate_actions(["SOXL"], "2016-01-01")


def test_iex_feed_request_is_not_cut_to_sip_delay_and_rows_are_tagged_iex(http, source):
    fake = http([bars_page("SOXL", [bar("2026-12-14T14:50:00Z")])])
    df = source.fetch_bars("SOXL", pd.Timestamp("2026-12-14 14:40", tz="UTC"), pd.Timestamp("2026-12-14 14:59", tz="UTC"),
                           feed="iex")
    p = fake.calls[0][2]["params"]
    assert val(p["feed"]) == "iex" and p["end"].startswith("2026-12-14T14:59:00")  # NOW 15:00 - 16분 보다 늦어도 그대로
    assert set(df["feed"]) == {"iex"}
