import numpy as np
import pandas as pd
import pytest

from soxl_dash.config import ChartSettings
from soxl_dash.core import indicators as ind
from soxl_dash.panels.chart_data import bar_value_table, compute_chart_data, to_markdown, warmup_bars

ET = "America/New_York"


def make_bars(days=("2026-12-08", "2026-12-09", "2026-12-10"), seed=0):
    rng = np.random.default_rng(seed)
    parts = []
    for d in days:
        idx = pd.date_range(f"{d} 04:00", f"{d} 19:59", freq="5min", tz=ET)
        parts.append(pd.DataFrame(index=idx))
    df = pd.concat(parts)
    n = len(df)
    close = 50 + rng.normal(0, 0.2, n).cumsum()
    open_ = close + rng.normal(0, 0.1, n)
    df["open"], df["close"] = open_, close
    df["high"] = np.maximum(open_, close) + rng.uniform(0, 0.15, n)
    df["low"] = np.minimum(open_, close) - rng.uniform(0, 0.15, n)
    df["volume"] = rng.integers(100, 5000, n).astype(float)
    df["trade_count"] = 10
    df["vwap"] = (df["high"] + df["low"] + df["close"]) / 3
    m = df.index.hour * 60 + df.index.minute
    df["session"] = np.select([m < 570, m < 960], ["pre", "regular"], "after")
    df["trading_date"] = pd.to_datetime(df.index.strftime("%Y-%m-%d"))
    return df


def daily_frame(prev_close=48.0, factors=(1.0, 1.0)):
    idx = pd.to_datetime(["2026-12-08", "2026-12-09"])
    return pd.DataFrame({"close": [47.0, prev_close], "adj_factor": list(factors)}, index=idx.rename("date"))


CFG = ChartSettings()
START = pd.Timestamp("2026-12-10 04:00", tz=ET)


def test_warmup_is_five_times_longest_period():
    assert warmup_bars(CFG) == 5 * 120
    assert warmup_bars(ChartSettings(sma=(5,), macd_slow=26, macd_signal=9, rsi_n=14)) == 5 * 35
    assert warmup_bars(ChartSettings(sma=(), rsi_on=False, macd_on=False, vwap_on=False)) == 0


def test_indicators_use_warmup_and_match_full_series():
    bars = make_bars()
    data = compute_chart_data(bars, START, CFG)
    assert data.bars.index[0] == START
    full_sma = ind.sma(bars["close"], 120)
    pd.testing.assert_series_equal(data.sma[120], full_sma[START:], check_names=False)
    assert data.sma[120].notna().all()  # 앞 구간(워밍업)에서 이미 채워졌다
    visible_only = ind.sma(bars.loc[START:, "close"], 120)
    assert visible_only.isna().any()


def test_rsi_macd_bollinger_follow_settings():
    bars = make_bars()
    cfg = ChartSettings(bollinger_on=True, bollinger_n=10, bollinger_k=1.5, rsi_n=9, macd_fast=5, macd_slow=13,
                        macd_signal=4)
    d = compute_chart_data(bars, START, cfg)
    pd.testing.assert_series_equal(d.rsi, ind.rsi(bars["close"], 9)[START:], check_names=False)
    pd.testing.assert_frame_equal(d.macd, ind.macd(bars["close"], 5, 13, 4).loc[START:])
    pd.testing.assert_frame_equal(d.bollinger, ind.bollinger(bars["close"], 10, 1.5).loc[START:])


def test_toggles_off_give_none():
    cfg = ChartSettings(rsi_on=False, macd_on=False, vwap_on=False, bollinger_on=False, sma=())
    d = compute_chart_data(make_bars(), START, cfg)
    assert d.rsi is None and d.macd is None and d.vwap is None and d.bollinger is None and d.sma == {}


def test_vwap_restarts_each_trading_day():
    bars = make_bars()
    d = compute_chart_data(bars, pd.Timestamp("2026-12-09 04:00", tz=ET), ChartSettings(vwap_anchor="pre"))
    day2_first = d.vwap[pd.Timestamp("2026-12-10 04:00", tz=ET)]
    assert day2_first == pytest.approx(bars.loc[pd.Timestamp("2026-12-10 04:00", tz=ET), "vwap"])


def test_vwap_anchor_regular_ignores_premarket_pre_anchor_includes_it():
    bars = make_bars()
    reg = compute_chart_data(bars, START, ChartSettings(vwap_anchor="regular"))
    pre = compute_chart_data(bars, START, ChartSettings(vwap_anchor="pre"))
    open_ts = pd.Timestamp("2026-12-10 09:30", tz=ET)
    assert reg.vwap[:open_ts].iloc[:-1].isna().all()
    assert reg.vwap[open_ts] == pytest.approx(bars.loc[open_ts, "vwap"])
    assert pre.vwap.notna().all()
    assert pre.vwap[open_ts] != pytest.approx(reg.vwap[open_ts])


def test_levels_for_latest_day():
    bars = make_bars()
    cfg = ChartSettings(premarket_high_low=True)
    d = compute_chart_data(bars, START, cfg, daily=daily_frame(prev_close=48.0))
    lv = {l.name: l.price for l in d.levels}
    day = bars[bars["trading_date"] == pd.Timestamp("2026-12-10")]
    reg, pre = day[day["session"] == "regular"], day[day["session"] == "pre"]
    assert lv["전일 종가"] == pytest.approx(48.0)
    assert lv["당일 고가"] == pytest.approx(reg["high"].max()) and lv["당일 저가"] == pytest.approx(reg["low"].min())
    assert lv["프리 고가"] == pytest.approx(pre["high"].max()) and lv["프리 저가"] == pytest.approx(pre["low"].min())


def test_prev_close_scaled_to_todays_price_units_when_today_in_daily():
    idx = pd.to_datetime(["2026-12-09", "2026-12-10"])
    daily = pd.DataFrame({"close": [2.4, 50.0], "adj_factor": [20.0, 1.0]}, index=idx.rename("date"))
    d = compute_chart_data(make_bars(), START, CFG, daily=daily)
    assert {l.name: l.price for l in d.levels}["전일 종가"] == pytest.approx(2.4 * 20.0 / 1.0)


def test_prev_close_without_todays_daily_row_uses_raw_previous_close():
    d = compute_chart_data(make_bars(), START, CFG, daily=daily_frame(prev_close=48.0, factors=(20.0, 20.0)))
    assert {l.name: l.price for l in d.levels}["전일 종가"] == pytest.approx(48.0)


def test_level_toggles_and_missing_daily():
    d = compute_chart_data(make_bars(), START, ChartSettings(prev_close=False, day_high_low=False))
    assert d.levels == []
    d2 = compute_chart_data(make_bars(), START, CFG, daily=None)
    assert "전일 종가" not in {l.name for l in d2.levels}


def test_levels_skipped_for_daily_timeframe():
    d = compute_chart_data(make_bars(), START, CFG, daily=daily_frame(), intraday=False)
    assert d.levels == []


def test_value_table_has_ohlcv_and_enabled_indicators_with_kst_and_et():
    bars = make_bars()
    d = compute_chart_data(bars, START, ChartSettings(bollinger_on=True))
    ts = pd.Timestamp("2026-12-10 10:00", tz=ET)
    t = bar_value_table(d, ts)
    names = list(t["항목"])
    for n in ("시가", "고가", "저가", "종가", "거래량", "SMA 5", "SMA 120", "VWAP", "볼린저 상단", "RSI(14)",
              "MACD", "MACD 시그널", "MACD 히스토그램"):
        assert n in names, n
    row = dict(zip(t["항목"], t["값"]))
    assert row["종가"] == pytest.approx(bars.loc[ts, "close"])
    assert row["SMA 20"] == pytest.approx(ind.sma(bars["close"], 20)[ts])
    assert t.attrs["kst"] == "2026-12-11 00:00" and t.attrs["et"] == "2026-12-10 10:00"


def test_value_table_uses_latest_bar_at_or_before_time():
    d = compute_chart_data(make_bars(), START, CFG)
    t = bar_value_table(d, pd.Timestamp("2026-12-10 10:03", tz=ET))
    assert t.attrs["et"] == "2026-12-10 10:00"


def test_value_table_before_first_bar_raises():
    d = compute_chart_data(make_bars(), START, CFG)
    with pytest.raises(ValueError):
        bar_value_table(d, pd.Timestamp("2026-12-01 10:00", tz=ET))


def test_markdown_copy_includes_symbol_timeframe_times_and_rows():
    d = compute_chart_data(make_bars(), START, CFG)
    t = bar_value_table(d, pd.Timestamp("2026-12-10 10:00", tz=ET))
    md = to_markdown(t, "SOXL", "5분")
    assert md.startswith("| 항목 | 값 |") or "SOXL" in md.splitlines()[0]
    assert "SOXL" in md and "5분" in md and "2026-12-11 00:00 KST" in md and "2026-12-10 10:00 ET" in md
    assert "| 종가 |" in md


# ---- 기간 해석 --------------------------------------------------------------------

from soxl_dash.panels.chart_data import resolve_range

DAYS = pd.to_datetime([d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-11-02", "2026-12-11")])


def test_range_today_and_5d_and_20d_end_at_last_trading_day():
    assert resolve_range(DAYS, "today") == (pd.Timestamp("2026-12-11"), pd.Timestamp("2026-12-11"))
    assert resolve_range(DAYS, "5d") == (pd.Timestamp("2026-12-07"), pd.Timestamp("2026-12-11"))
    assert resolve_range(DAYS, "20d") == (pd.Timestamp("2026-11-16"), pd.Timestamp("2026-12-11"))


def test_range_picked_date_is_single_day_snapped_to_trading_day():
    assert resolve_range(DAYS, "date", pd.Timestamp("2026-12-09")) == (pd.Timestamp("2026-12-09"),) * 2
    assert resolve_range(DAYS, "date", pd.Timestamp("2026-12-12")) == (pd.Timestamp("2026-12-11"),) * 2  # 토요일
    assert resolve_range(DAYS, "date", pd.Timestamp("2027-02-01")) == (pd.Timestamp("2026-12-11"),) * 2


def test_range_with_fewer_days_than_requested():
    assert resolve_range(DAYS[:3], "20d")[0] == DAYS[0]


def test_range_unknown_choice_or_empty_calendar():
    with pytest.raises(ValueError):
        resolve_range(DAYS, "week")
    with pytest.raises(ValueError):
        resolve_range(DAYS[:0], "5d")


from soxl_dash.panels.chart_data import needs_adjustment


def test_needs_adjustment_only_when_factor_jumps_inside_the_span():
    idx = pd.to_datetime(["2026-03-03", "2026-03-04", "2026-03-05", "2026-03-06"])
    split = pd.DataFrame({"adj_factor": [20.0, 20.0, 1.0, 1.0]}, index=idx)
    assert needs_adjustment(split) is True
    small = pd.DataFrame({"adj_factor": [1.002, 1.002, 1.0, 1.0]}, index=idx)  # 배당 정도의 변화
    assert needs_adjustment(small) is False
    assert needs_adjustment(split.iloc[2:]) is False  # 분할일 이후만 보면 필요 없다
    assert needs_adjustment(split.iloc[0:0]) is False


# ---- 잠정 봉 -------------------------------------------------------------------------

def with_provisional(n_tail=6):
    bars = make_bars()
    bars["provisional"] = False
    bars.iloc[-n_tail:, bars.columns.get_loc("provisional")] = True
    return bars


def test_price_indicators_use_provisional_bars_but_volume_and_vwap_do_not():
    bars = with_provisional()
    d = compute_chart_data(bars, START, CFG)
    tail = bars.index[-6:]
    assert d.sma[20].loc[tail].notna().all() and d.rsi.loc[tail].notna().all() and d.macd.loc[tail].notna().all().all()
    pd.testing.assert_series_equal(d.sma[20], ind.sma(bars["close"], 20)[START:], check_names=False)
    assert d.vwap.loc[tail].isna().all()  # VWAP 은 확정 봉만으로
    assert d.volume.loc[tail].isna().all() and d.volume.iloc[:-6].notna().all()


def test_vwap_on_confirmed_part_is_unchanged_by_provisional_tail():
    bars = with_provisional()
    d = compute_chart_data(bars, START, CFG)
    plain = compute_chart_data(bars.drop(columns="provisional").iloc[:-6], START, CFG)
    pd.testing.assert_series_equal(d.vwap.iloc[:-6], plain.vwap, check_names=False)


def test_without_provisional_column_volume_is_the_bar_volume():
    d = compute_chart_data(make_bars(), START, CFG)
    pd.testing.assert_series_equal(d.volume, make_bars().loc[START:, "volume"], check_names=False)
    assert d.provisional_count == 0


def test_provisional_count_and_last_times():
    d = compute_chart_data(with_provisional(), START, CFG)
    assert d.provisional_count == 6
    assert d.last_confirmed == d.bars.index[-7] and d.last_provisional == d.bars.index[-1]
