"""참조 구현 검증. 실행: pytest reference/ -q

src/ 구현을 만들 때 이 테스트의 입력과 기대값을 그대로 가져가 대조한다.
"""
import math

import numpy as np
import pandas as pd
import pytest

import algorithms_reference as ar


def _series(vals):
    return pd.Series(vals, dtype=float)


# --- 세션, 리샘플 ----------------------------------------------------------

def _minute_bars(start, periods, base=100.0):
    idx = pd.date_range(start, periods=periods, freq="1min", tz="America/New_York")
    px = base + np.arange(periods) * 0.01
    df = pd.DataFrame(
        {
            "open": px,
            "high": px + 0.02,
            "low": px - 0.02,
            "close": px + 0.01,
            "volume": 100.0,
            "vwap": px,
            "trade_count": 10,
        },
        index=idx,
    )
    df["session"] = ar.session_labels(df.index)
    df["trading_date"] = df.index.date
    return df


def test_session_labels_boundaries():
    idx = pd.DatetimeIndex(
        ["2026-12-10 03:59", "2026-12-10 04:00", "2026-12-10 09:29", "2026-12-10 09:30",
         "2026-12-10 15:59", "2026-12-10 16:00", "2026-12-10 19:59", "2026-12-10 20:00"],
        tz="America/New_York",
    )
    assert list(ar.session_labels(idx)) == [
        "overnight", "pre", "pre", "regular", "regular", "after", "after", "overnight"]


def test_session_labels_early_close():
    idx = pd.DatetimeIndex(["2026-11-27 12:59", "2026-11-27 13:00", "2026-11-27 17:00"], tz="America/New_York")
    out = ar.session_labels(idx, regular_close_min=13 * 60, after_end_min=17 * 60)
    assert list(out) == ["regular", "after", "overnight"]


def test_resample_does_not_cross_sessions():
    bars = _minute_bars("2026-12-10 09:00", 90)  # 09:00~10:29
    out = ar.resample_bars(bars, 60)
    starts = [t.strftime("%H:%M") for t in out.index]
    assert starts == ["09:00", "09:30"]          # 프리 09:00 봉은 30분짜리, 정규장은 09:30 에 새로 시작
    assert out.iloc[0]["volume"] == 30 * 100.0
    assert out.iloc[1]["volume"] == 60 * 100.0
    assert out.iloc[1]["open"] == bars.loc[pd.Timestamp("2026-12-10 09:30", tz="America/New_York"), "open"]
    assert out.iloc[1]["close"] == bars.iloc[-1]["close"]


def test_resample_5min_ohlcv():
    bars = _minute_bars("2026-12-10 09:30", 10)
    out = ar.resample_bars(bars, 5)
    assert len(out) == 2
    first = bars.iloc[:5]
    assert out.iloc[0]["open"] == first["open"].iloc[0]
    assert out.iloc[0]["high"] == first["high"].max()
    assert out.iloc[0]["low"] == first["low"].min()
    assert out.iloc[0]["close"] == first["close"].iloc[-1]
    assert out.iloc[0]["volume"] == 500.0
    assert out.iloc[0]["vwap"] == pytest.approx(first["vwap"].mean())


def test_resample_has_no_lookahead():
    bars = _minute_bars("2026-12-10 09:30", 60)
    full = ar.resample_bars(bars, 5)
    part = ar.resample_bars(bars.iloc[:30], 5)
    pd.testing.assert_frame_equal(full.iloc[: len(part)], part)


# --- 지표 -------------------------------------------------------------------

def test_sma():
    out = ar.sma(_series([1, 2, 3, 4, 5]), 3)
    assert np.isnan(out.iloc[1])
    assert list(out.iloc[2:]) == [2.0, 3.0, 4.0]


def test_ema_matches_recursion():
    x = _series([10, 11, 12, 11, 13, 14])
    n = 3
    a = 2 / (n + 1)
    exp = [x.iloc[0]]
    for v in x.iloc[1:]:
        exp.append(a * v + (1 - a) * exp[-1])
    assert ar.ema(x, n).tolist() == pytest.approx(exp)


def test_rma_seed_and_recursion():
    out = ar.rma(_series([1, 2, 3, 4, 5]), 3)
    assert np.isnan(out.iloc[1])
    assert out.iloc[2] == pytest.approx(2.0)
    assert out.iloc[3] == pytest.approx((2.0 * 2 + 4) / 3)
    assert out.iloc[4] == pytest.approx(((2.0 * 2 + 4) / 3 * 2 + 5) / 3)


def test_rsi_extremes_and_hand_calc():
    up = _series(np.arange(1, 40))
    assert ar.rsi(up, 14).iloc[-1] == 100.0
    # n=2 손계산: 종가 10, 11, 10, 12
    # 변화 +1, -1, +2 → 시드(처음 2개): 평균상승 0.5, 평균하락 0.5 → RSI 50
    # 다음: 평균상승 (0.5+2)/2 = 1.25, 평균하락 (0.5+0)/2 = 0.25 → RS 5 → RSI 83.333
    out = ar.rsi(_series([10, 11, 10, 12]), 2)
    assert np.isnan(out.iloc[1])
    assert out.iloc[2] == pytest.approx(50.0)
    assert out.iloc[3] == pytest.approx(100 - 100 / 6)


def test_macd_consistency():
    x = _series(np.linspace(100, 110, 80) + np.sin(np.arange(80)))
    m = ar.macd(x)
    assert (m["hist"] == m["macd"] - m["signal"]).all()
    assert m["macd"].iloc[0] == 0.0  # 두 EMA 모두 첫 값에서 시작


def test_bollinger_population_std():
    x = _series([1, 2, 3])
    b = ar.bollinger(x, 3, 2.0)
    sd = math.sqrt(2 / 3)
    assert b["mid"].iloc[-1] == pytest.approx(2.0)
    assert b["upper"].iloc[-1] == pytest.approx(2 + 2 * sd)
    assert b["lower"].iloc[-1] == pytest.approx(2 - 2 * sd)


def test_true_range_and_atr():
    h = _series([10, 12, 11])
    l = _series([9, 10, 8])
    c = _series([9.5, 11, 9])
    tr = ar.true_range(h, l, c)
    assert tr.tolist() == pytest.approx([1.0, 2.5, 3.0])  # H-L, |12-9.5|, |8-11|
    assert ar.atr(h, l, c, 2).iloc[1] == pytest.approx(1.75)
    assert ar.atr(h, l, c, 2).iloc[2] == pytest.approx((1.75 + 3.0) / 2)


def test_dmi_trending_market():
    n = 80
    base = np.arange(n, dtype=float)
    d = ar.dmi(_series(base + 1), _series(base), _series(base + 0.5), 14)
    assert d["plus_di"].iloc[-1] > 0 and d["minus_di"].iloc[-1] == 0
    assert d["adx"].iloc[-1] == pytest.approx(100.0)
    d2 = ar.dmi(_series(-base + 1), _series(-base), _series(-base + 0.5), 14)
    assert d2["minus_di"].iloc[-1] > d2["plus_di"].iloc[-1]


def test_session_vwap_resets():
    bars = pd.DataFrame({"vwap": [10.0, 20.0, 30.0, 40.0], "volume": [1.0, 3.0, 1.0, 1.0]})
    key = pd.Series(["d1", "d1", "d2", "d2"])
    out = ar.session_vwap(bars, key)
    assert out.tolist() == pytest.approx([10.0, 17.5, 30.0, 35.0])


def test_ibs():
    assert ar.ibs(10.0, 8.0, 8.5) == pytest.approx(0.25)
    assert ar.ibs(10.0, 10.0, 10.0) == 0.5
    s = ar.ibs(_series([10, 5]), _series([8, 5]), _series([10, 5]))
    assert s.tolist() == [1.0, 0.5]


# --- 비용 -------------------------------------------------------------------

def test_cost_round_trip_matches_plan():
    # 2026-12-10 종가 기준, 100만원(약 667달러) 주문
    soxl = ar.net_return(30.56, 30.56, 21)
    soxs = ar.net_return(54.81, 54.81, 12)
    assert soxl * 1e4 == pytest.approx(-23.5, abs=0.1)
    assert soxs * 1e4 == pytest.approx(-22.0, abs=0.1)


def test_cost_stress_doubles():
    base = ar.net_return(30.56, 30.56, 21)
    twice = ar.net_return(30.56, 30.56, 21, ar.CostModel(cost_multiplier=2.0))
    assert twice == pytest.approx(2 * base, rel=0.01)


def test_cost_low_price_spread_dominates():
    # 역분할 전 SOXS 처럼 가격이 낮으면 1센트 스프레드가 커진다
    r = ar.net_return(3.00, 3.00, 222)
    assert r * 1e4 < -50


def test_breakeven_win_rate_table():
    cases = {
        (0.06, 0.0): 36.2, (0.06, 0.00235): 38.7, (0.06, 0.00535): 41.9,
        (0.10, 0.0): 25.4, (0.10, 0.00235): 27.1, (0.10, 0.00535): 29.4,
        (0.15, 0.0): 18.5, (0.15, 0.00235): 19.8, (0.15, 0.00535): 21.4,
    }
    for (tp, cost), want in cases.items():
        assert ar.breakeven_win_rate(tp, 0.034, cost) * 100 == pytest.approx(want, abs=0.06)


# --- 브래킷 -----------------------------------------------------------------

def _ohlc(rows):
    a = np.array(rows, dtype=float)
    return a[:, 0], a[:, 1], a[:, 2], a[:, 3]


def test_bracket_take_profit():
    o, h, l, c = _ohlc([[100, 101, 99.5, 100.5], [100.5, 106.5, 100, 106]])
    r = ar.simulate_bracket(o, h, l, c, 0, 1, tp=0.06, sl=0.034)
    assert (r.outcome, r.exit_index) == ("TP", 1)
    assert r.exit_price == pytest.approx(106.0)
    assert r.gross_return == pytest.approx(0.06)


def test_bracket_stop_loss():
    o, h, l, c = _ohlc([[100, 101, 99.5, 100.5], [100.5, 101, 96, 97]])
    r = ar.simulate_bracket(o, h, l, c, 0, 1, tp=0.06, sl=0.034)
    assert r.outcome == "SL"
    assert r.gross_return == pytest.approx(-0.034)


def test_bracket_same_bar_both_hit_is_stop():
    o, h, l, c = _ohlc([[100, 107, 96, 100]])
    r = ar.simulate_bracket(o, h, l, c, 0, 0, tp=0.06, sl=0.034)
    assert r.outcome == "SL"


def test_bracket_gap_down_fills_at_open():
    o, h, l, c = _ohlc([[100, 100.5, 99.5, 100], [95, 96, 94, 95.5]])
    r = ar.simulate_bracket(o, h, l, c, 0, 1, tp=0.06, sl=0.034)
    assert r.outcome == "SL"
    assert r.exit_price == 95.0
    assert r.gross_return == pytest.approx(-0.05)


def test_bracket_gap_up_fills_at_open():
    o, h, l, c = _ohlc([[100, 100.5, 99.5, 100], [108, 109, 95, 96]])
    r = ar.simulate_bracket(o, h, l, c, 0, 1, tp=0.06, sl=0.034)
    assert r.outcome == "TP"
    assert r.exit_price == 108.0


def test_bracket_time_exit():
    o, h, l, c = _ohlc([[100, 101, 99, 100.5], [100.5, 102, 99, 101.5]])
    r = ar.simulate_bracket(o, h, l, c, 0, 1, tp=0.06, sl=0.034)
    assert (r.outcome, r.exit_price) == ("TIME", 101.5)


def test_bracket_manual_stop_delay():
    o, h, l, c = _ohlc([[100, 101, 99.5, 100.5], [100.5, 101, 96, 97], [95.5, 96, 95, 95.2]])
    r = ar.simulate_bracket(o, h, l, c, 0, 2, tp=0.06, sl=0.034, sl_fill="next_open")
    assert (r.outcome, r.exit_index, r.exit_price) == ("SL", 2, 95.5)


# --- 구간, 표, 부트스트랩 ---------------------------------------------------

def test_wilson_known_value():
    lo, hi = ar.wilson_interval(50, 100)
    assert lo == pytest.approx(0.4038, abs=1e-4)
    assert hi == pytest.approx(0.5962, abs=1e-4)
    lo0, hi0 = ar.wilson_interval(0, 10)
    assert lo0 == pytest.approx(0.0, abs=1e-12) and 0.25 < hi0 < 0.31


def test_conditional_table_shape():
    labels = pd.Series(["a", "a", "a", "b", "b"])
    outcome = pd.Series([0.01, -0.02, 0.03, 0.01, 0.01])
    t = ar.conditional_table(labels, outcome)
    assert t.loc["a", "n"] == 3
    assert t.loc["a", "win_rate"] == pytest.approx(2 / 3)
    assert t.loc["a", "mean"] == pytest.approx(0.02 / 3)
    assert t.loc["a", "win_lo"] < 2 / 3 < t.loc["a", "win_hi"]


def test_bootstrap_ci_covers_true_mean():
    rng = np.random.default_rng(1)
    x = rng.normal(0.001, 0.02, 1500)
    lo, hi = ar.bootstrap_mean_ci(x, mean_block=5, n_boot=2000, seed=2)
    assert lo < x.mean() < hi
    assert (hi - lo) == pytest.approx(2 * 1.96 * 0.02 / math.sqrt(1500), rel=0.25)


# --- 무작위 기준선 ----------------------------------------------------------

def test_random_benchmark_no_edge_and_edge():
    rng = np.random.default_rng(3)
    pool = rng.normal(-0.002, 0.03, 2500)          # 무작위 진입의 순수익률 (평균 = -비용)
    pools = [pool] * 300
    no_edge = rng.choice(pool, 300)
    res0 = ar.random_benchmark(no_edge, pools, n_draws=4000, seed=4)
    assert res0["random_mean"] == pytest.approx(pool.mean(), abs=5e-4)
    assert res0["p_value"] > 0.005
    with_edge = no_edge + 0.008
    res1 = ar.random_benchmark(with_edge, pools, n_draws=4000, seed=4)
    assert res1["p_value"] < 0.005
    assert res1["percentile"] > 0.995


# --- 샤프, DSR, PBO ---------------------------------------------------------

def test_expected_max_sharpe_grows_with_trials():
    v = 0.0005
    assert ar.expected_max_sharpe(1, v) == 0.0
    assert ar.expected_max_sharpe(10, v) < ar.expected_max_sharpe(100, v)
    # N=10: sqrt(V) * (0.4228*z(0.9) + 0.5772*z(1-1/(10e)))
    want = math.sqrt(v) * ((1 - ar.EULER_GAMMA) * 1.2815515655 + ar.EULER_GAMMA * 1.7882)
    assert ar.expected_max_sharpe(10, v) == pytest.approx(want, rel=1e-3)


def test_dsr_penalises_trials():
    rng = np.random.default_rng(5)
    r = rng.normal(0.0008, 0.01, 1500)             # 일별 샤프 약 0.08 (연 1.27)
    one = ar.deflated_sharpe(r, n_trials=1, var_sr_trials=0.0)
    many = ar.deflated_sharpe(r, n_trials=200, var_sr_trials=0.03 ** 2)
    assert one > 0.99
    assert many < one
    # N=1 이면 PSR(기준 0)과 같다
    s = pd.Series(r)
    psr = ar.probabilistic_sharpe(ar.sharpe(r), 0.0, len(r), float(s.skew()), float(s.kurt()) + 3)
    assert one == pytest.approx(psr)


def test_pbo_noise_vs_real_edge():
    pbos = []
    for seed in range(12):
        noise = np.random.default_rng(seed).normal(0, 0.01, (800, 20))
        res = ar.pbo_cscv(noise, n_blocks=8)
        assert res["n_combinations"] == 70
        pbos.append(res["pbo"])
        edge = noise.copy()
        edge[:, 7] += 0.004                        # 한 설정만 진짜 우위
        assert ar.pbo_cscv(edge, n_blocks=8)["pbo"] < 0.1
    # 잡음뿐이면 평균은 0.5 근처, 자료 하나하나는 크게 흔들린다
    assert 0.35 < float(np.mean(pbos)) < 0.70
    assert min(pbos) > 0.15


# --- 검출력 -----------------------------------------------------------------

def test_min_detectable_sharpe_table():
    table = {3: (1.13, 1.62, 1.49, 1.97), 5: (0.88, 1.25, 1.15, 1.53), 11: (0.59, 0.84, 0.78, 1.03)}
    for years, (a, b, c, d) in table.items():
        assert ar.min_detectable_sharpe(years, 1.96, 0.5) == pytest.approx(a, abs=0.006)
        assert ar.min_detectable_sharpe(years, 1.96, 0.8) == pytest.approx(b, abs=0.006)
        assert ar.min_detectable_sharpe(years, 2.576, 0.5) == pytest.approx(c, abs=0.006)
        assert ar.min_detectable_sharpe(years, 2.576, 0.8) == pytest.approx(d, abs=0.006)


def test_hit_rate_sample_sizes():
    assert ar.n_for_hit_rate(0.53) == 2178
    assert ar.n_for_hit_rate(0.55) == 783
    assert ar.n_for_hit_rate(0.60) == 194


# --- 레버리지 ETF, 국면 -----------------------------------------------------

def test_letf_rebalance():
    assert ar.letf_rebalance_fraction(3, 0.01) == pytest.approx(0.06)
    assert ar.letf_rebalance_fraction(-3, 0.01) == pytest.approx(0.12)
    assert ar.letf_rebalance_fraction(3, -0.02) == pytest.approx(-0.12)


def test_regime_labels_have_no_lookahead():
    rng = np.random.default_rng(7)
    idx = pd.bdate_range("2023-01-02", periods=420)
    close = pd.Series(30 * np.exp(np.cumsum(rng.normal(0, 0.04, len(idx)))), index=idx)
    full = ar.regime_labels(close)
    assert set(full["vol"].dropna().unique()) <= {"low", "mid", "high"}
    assert full["vol"].notna().sum() > 100
    for t in (300, 350, 419):
        part = ar.regime_labels(close.iloc[: t + 1])
        assert part["trend"].iloc[-1] == full["trend"].iloc[t]
        assert part["vol"].iloc[-1] == full["vol"].iloc[t]
    # 당일 종가를 바꿔도 당일 라벨은 그대로여야 한다
    bumped = close.copy()
    bumped.iloc[-1] *= 1.5
    assert ar.regime_labels(bumped).iloc[-1][["trend", "vol"]].tolist() == full.iloc[-1][["trend", "vol"]].tolist()
