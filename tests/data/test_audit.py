import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from dataclasses import replace

from soxl_dash.config import AuditSettings, ExpectedSplit
from soxl_dash.core.sessions import make_calendar
from soxl_dash.data.audit import render_markdown, run_audit
from soxl_dash.data.store import Store

from .fakes import settings as base_settings
from .helpers import T0, minute_bars

DAYS = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-03-02", "2026-03-27")]  # 20 weekdays
EARLY = "2026-03-06"
SPLIT = "2026-03-12"
NOW = pd.Timestamp("2026-04-01 12:00", tz="UTC")


def audit_settings(expected=((("SOXS", SPLIT, 20.0)),)):
    s = base_settings()
    return replace(s, audit=AuditSettings(expected_reverse_splits=tuple(ExpectedSplit(*e) for e in expected)))


def build(tmp_path, anti=True, seed=1):
    store = Store(tmp_path)
    store.write_calendar(make_calendar(DAYS, early=[EARLY]))
    rng = np.random.default_rng(seed)
    r = rng.normal(0, 0.02, len(DAYS))
    r_l = 3 * r
    r_s = -3 * r if anti else rng.normal(0, 0.06, len(DAYS))
    adj = {"SOXL": 50 * np.cumprod(1 + r_l), "SOXS": 20 * np.cumprod(1 + r_s)}
    split_pos = DAYS.index(SPLIT)
    for sym in ("SOXL", "SOXS"):
        for i, d in enumerate(DAYS):
            end = "12:59" if d == EARLY else "15:59"
            store.write_bars(sym, minute_bars(d, "09:30", end, base=adj[sym][i], seed=i + (0 if sym == "SOXL" else 99)))
        factor = np.ones(len(DAYS))
        if sym == "SOXS":
            factor[:split_pos] = 20.0
        raw_close = adj[sym] / factor
        dates = pd.to_datetime(DAYS)
        raw = pd.DataFrame({"date": dates, "open": raw_close, "high": raw_close * 1.02, "low": raw_close * 0.98,
                            "close": raw_close, "volume": 1e6})
        a = raw.copy()
        a["close"] = adj[sym]
        store.write_daily(sym, raw, a)
    actions = pd.DataFrame({"symbol": ["SOXS"], "type": ["reverse_split"], "ex_date": pd.to_datetime([SPLIT]),
                            "process_date": pd.to_datetime([SPLIT]), "old_rate": [20.0], "new_rate": [1.0],
                            "raw_json": ["{}"]})
    store.write_corporate_actions(actions)
    return store


def by_name(report):
    return {r.name: r for r in report.results}


@pytest.fixture()
def healthy(tmp_path):
    return build(tmp_path)


def test_healthy_data_passes_every_judge_check(healthy):
    rep = run_audit(healthy, audit_settings(), now=NOW)
    failed = [r.name for r in rep.results if r.kind == "judge" and not r.passed]
    assert failed == [] and rep.ok


def test_every_check_listed_with_kind(healthy):
    names = by_name(run_audit(healthy, audit_settings(), now=NOW))
    judge = {"거래일 누락", "중복", "가격 정합성", "역분할 전후", "서머타임 주", "조기 폐장", "일간 수익률 상관"}
    info = {"vwap 범위", "정규장 결측률", "분봉과 일봉 대조", "분 단위 일관성", "이상값"}
    assert {n for n, r in names.items() if r.kind == "judge"} == judge
    assert {n for n, r in names.items() if r.kind == "info"} == info
    assert all(names[n].passed is None for n in info)


# ---- 판정 항목이 실패해야 하는 경우 -------------------------------------------

def test_missing_trading_day_fails_and_lists_the_date(healthy):
    path = healthy._bars_path("SOXL", 2026)
    df = pd.read_parquet(path)
    et = df["ts"].dt.tz_convert("America/New_York")
    df = df[et.dt.strftime("%Y-%m-%d") != "2026-03-18"]
    pq.write_table(pa.Table.from_pandas(df, preserve_index=False), path)
    r = by_name(run_audit(healthy, audit_settings(), now=NOW))["거래일 누락"]
    assert r.passed is False
    assert "2026-03-18" in r.detail.to_string()


def test_in_progress_trading_day_is_not_missing(tmp_path):
    store = build(tmp_path)
    cal = make_calendar(DAYS + ["2026-03-30"], early=[EARLY])
    store.write_calendar(cal)
    now = pd.Timestamp("2026-03-30 14:00", tz="UTC")  # 10:00 ET, session still open
    assert by_name(run_audit(store, audit_settings(), now=now))["거래일 누락"].passed is True


def test_duplicate_keys_fail(healthy):
    path = healthy._bars_path("SOXS", 2026)
    df = pd.read_parquet(path)
    pq.write_table(pa.Table.from_pandas(pd.concat([df, df.iloc[:3]], ignore_index=True), preserve_index=False), path)
    r = by_name(run_audit(healthy, audit_settings(), now=NOW))["중복"]
    assert r.passed is False and "3" in r.summary


@pytest.mark.parametrize("column, value", [("high", 1.0), ("low", 1e6), ("volume", -5.0)])
def test_price_integrity_violations_fail(healthy, column, value):
    path = healthy._bars_path("SOXL", 2026)
    df = pd.read_parquet(path)
    df.loc[df.index[10], column] = value
    pq.write_table(pa.Table.from_pandas(df, preserve_index=False), path)
    r = by_name(run_audit(healthy, audit_settings(), now=NOW))["가격 정합성"]
    assert r.passed is False and len(r.detail) >= 1


def test_vwap_outside_range_is_information_only(healthy):
    path = healthy._bars_path("SOXL", 2026)
    df = pd.read_parquet(path)
    df.loc[df.index[5], "vwap"] = 1e6
    pq.write_table(pa.Table.from_pandas(df, preserve_index=False), path)
    rep = run_audit(healthy, audit_settings(), now=NOW)
    r = by_name(rep)["vwap 범위"]
    assert r.passed is None and "1" in r.summary
    assert rep.ok


# ---- 역분할 -----------------------------------------------------------------

def rewrite_daily(store, symbol, fn):
    path = store._daily_path(symbol)
    df = pd.read_parquet(path)
    fn(df)
    raw = df[["date", "open", "high", "low", "close", "volume"]]
    adj = df[["date", "adj_close"]].rename(columns={"adj_close": "close"})
    store.write_daily(symbol, raw, adj)


def test_split_passes_with_correct_factors(healthy):
    r = by_name(run_audit(healthy, audit_settings(), now=NOW))["역분할 전후"]
    assert r.passed is True


def test_split_factor_off_by_one_percent_fails(healthy):
    def tamper(df):
        df.loc[df["date"] < pd.Timestamp(SPLIT), "adj_close"] *= 1.01
    rewrite_daily(healthy, "SOXS", tamper)
    r = by_name(run_audit(healthy, audit_settings(), now=NOW))["역분할 전후"]
    assert r.passed is False


def test_split_factor_within_half_percent_passes(healthy):
    def tamper(df):
        df.loc[df["date"] < pd.Timestamp(SPLIT), "adj_close"] *= 1.004
    rewrite_daily(healthy, "SOXS", tamper)
    assert by_name(run_audit(healthy, audit_settings(), now=NOW))["역분할 전후"].passed is True


def test_split_day_return_sum_over_2pp_fails(healthy):
    def tamper(df):
        df.loc[df["date"] == pd.Timestamp(SPLIT), "adj_close"] *= 1.05
        df.loc[df["date"] > pd.Timestamp(SPLIT), "adj_close"] *= 1.05
    rewrite_daily(healthy, "SOXL", tamper)
    r = by_name(run_audit(healthy, audit_settings(), now=NOW))["역분할 전후"]
    assert r.passed is False and "합" in r.summary


def test_no_reverse_split_in_table_fails(healthy):
    empty = pd.DataFrame({c: pd.Series(dtype="float64") for c in
                          ["symbol", "type", "ex_date", "process_date", "old_rate", "new_rate", "raw_json"]})
    healthy.write_corporate_actions(empty)
    r = by_name(run_audit(healthy, audit_settings(), now=NOW))["역분할 전후"]
    assert r.passed is False and "기업 행위" in r.summary


def test_unexpected_event_dates_are_reported_but_not_failed(healthy):
    rep = run_audit(healthy, audit_settings(expected=(("SOXS", "2026-03-05", 20.0), ("SOXS", SPLIT, 20.0))), now=NOW)
    r = by_name(rep)["역분할 전후"]
    assert r.passed is True
    assert "2026-03-05" in r.summary  # 표에 없는 기대 사건
    rep2 = run_audit(healthy, audit_settings(expected=()), now=NOW)
    assert SPLIT in by_name(rep2)["역분할 전후"].summary  # 기대에 없는 표의 사건


def test_split_detail_has_five_days_before_and_after_for_both_symbols(healthy):
    d = by_name(run_audit(healthy, audit_settings(), now=NOW))["역분할 전후"].detail
    assert set(d["symbol"]) == {"SOXL", "SOXS"}
    one = d[d["symbol"] == "SOXS"]
    assert list(one.columns)[:5] == ["symbol", "date", "raw_close", "adj_factor", "adj_return"]
    assert len(one) == 11
    assert one["adj_factor"].iloc[4] == pytest.approx(20.0) and one["adj_factor"].iloc[5] == pytest.approx(1.0)


# ---- 서머타임, 조기 폐장 ----------------------------------------------------

def test_dst_week_passes_and_missing_0930_bar_fails(healthy):
    assert by_name(run_audit(healthy, audit_settings(), now=NOW))["서머타임 주"].passed is True
    path = healthy._bars_path("SOXL", 2026)
    df = pd.read_parquet(path)
    drop = df["ts"] == pd.Timestamp("2026-03-09 13:30", tz="UTC")  # 09:30 EDT after the 03-08 switch
    assert drop.sum() == 1
    pq.write_table(pa.Table.from_pandas(df[~drop], preserve_index=False), path)
    r = by_name(run_audit(healthy, audit_settings(), now=NOW))["서머타임 주"]
    assert r.passed is False and "2026-03-09" in r.detail.to_string()


def test_early_close_day_has_no_regular_bar_after_13h(healthy):
    r = by_name(run_audit(healthy, audit_settings(), now=NOW))["조기 폐장"]
    assert r.passed is True and EARLY in r.detail.to_string()


# ---- 상관 --------------------------------------------------------------------

def test_correlation_pass_value_reported(healthy):
    r = by_name(run_audit(healthy, audit_settings(), now=NOW))["일간 수익률 상관"]
    assert r.passed is True and "-0.99" in r.summary or "-1.00" in r.summary


def test_weak_correlation_fails_and_lists_ten_days_with_largest_sums(tmp_path):
    store = build(tmp_path, anti=False)
    r = by_name(run_audit(store, audit_settings(), now=NOW))["일간 수익률 상관"]
    assert r.passed is False
    assert len(r.detail) == 10
    sums = (r.detail["ret_SOXL"] + r.detail["ret_SOXS"]).abs()
    assert sums.is_monotonic_decreasing
    assert {"date", "ret_SOXL", "ret_SOXS", "adj_factor_SOXL", "adj_factor_SOXS"} <= set(r.detail.columns)


# ---- 보고서 ------------------------------------------------------------------

def test_markdown_report_has_period_sealed_notice_and_all_checks(healthy):
    rep = run_audit(healthy, audit_settings(), now=NOW)
    md = render_markdown(rep)
    assert "봉인 구간(2026-01~2026-12) 포함" in md
    assert "2026-03-02" in md and "2026-03-27" in md
    for r in rep.results:
        assert r.name in md
    assert "정보" in md and "통과" in md
    assert "증권사 차트" in md  # 수동 대조 항목


def test_markdown_marks_failures(tmp_path):
    store = build(tmp_path, anti=False)
    md = render_markdown(run_audit(store, audit_settings(), now=NOW))
    assert "실패" in md


def test_minute_vs_daily_reports_match_rate(healthy):
    r = by_name(run_audit(healthy, audit_settings(), now=NOW))["분봉과 일봉 대조"]
    assert r.passed is None and r.detail is not None and "%" in r.summary


def test_outliers_listed_over_ten_percent(healthy):
    path = healthy._bars_path("SOXL", 2026)
    df = pd.read_parquet(path)
    df.loc[df.index[100], "close"] *= 1.5
    pq.write_table(pa.Table.from_pandas(df, preserve_index=False), path)
    r = by_name(run_audit(healthy, audit_settings(), now=NOW))["이상값"]
    assert r.passed is None and len(r.detail) >= 1
