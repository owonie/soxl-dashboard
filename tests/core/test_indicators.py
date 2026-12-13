import numpy as np
import pandas as pd
import pytest

import algorithms_reference as ar
from soxl_dash.core import indicators as ind

ATOL = 1e-9


def ohlc(n=400, seed=0, nan_prefix=0):
    rng = np.random.default_rng(seed)
    close = 50 + rng.normal(0, 0.4, n).cumsum()
    open_ = close + rng.normal(0, 0.2, n)
    high = np.maximum(open_, close) + rng.uniform(0, 0.3, n)
    low = np.minimum(open_, close) - rng.uniform(0, 0.3, n)
    idx = pd.date_range("2026-12-01 09:30", periods=n, freq="1min", tz="America/New_York")
    df = pd.DataFrame({"open": open_, "high": high, "low": low, "close": close,
                       "volume": rng.integers(100, 5000, n).astype(float)}, index=idx)
    df["vwap"] = (df["high"] + df["low"] + df["close"]) / 3
    if nan_prefix:
        df.iloc[:nan_prefix] = np.nan
    return df


def same(a, b):
    a, b = pd.DataFrame(a), pd.DataFrame(b)
    pd.testing.assert_frame_equal(a, b, check_exact=False, atol=ATOL, rtol=0)


@pytest.mark.parametrize("n", [1, 5, 20, 120])
def test_sma(n):
    d = ohlc()
    pd.testing.assert_series_equal(ind.sma(d["close"], n), ar.sma(d["close"], n), atol=ATOL, rtol=0)


@pytest.mark.parametrize("n", [3, 9, 26])
def test_ema(n):
    d = ohlc()
    pd.testing.assert_series_equal(ind.ema(d["close"], n), ar.ema(d["close"], n), atol=ATOL, rtol=0)


@pytest.mark.parametrize("n", [2, 14, 50])
@pytest.mark.parametrize("prefix", [0, 7])
def test_rma(n, prefix):
    d = ohlc(nan_prefix=prefix)
    pd.testing.assert_series_equal(ind.rma(d["close"], n), ar.rma(d["close"], n), atol=ATOL, rtol=0)


def test_rma_shorter_than_n_is_all_nan():
    s = pd.Series([1.0, 2.0, 3.0])
    assert ind.rma(s, 5).isna().all()


@pytest.mark.parametrize("n", [5, 14])
def test_rsi(n):
    d = ohlc()
    pd.testing.assert_series_equal(ind.rsi(d["close"], n), ar.rsi(d["close"], n), atol=ATOL, rtol=0)


def test_rsi_monotonic_up_is_100():
    s = pd.Series(np.arange(1.0, 60.0))
    out = ind.rsi(s, 14)
    assert out.dropna().eq(100.0).all()
    pd.testing.assert_series_equal(out, ar.rsi(s, 14), atol=ATOL, rtol=0)


def test_macd():
    d = ohlc()
    same(ind.macd(d["close"]), ar.macd(d["close"]))
    same(ind.macd(d["close"], 5, 13, 4), ar.macd(d["close"], 5, 13, 4))


def test_bollinger_uses_population_std():
    d = ohlc()
    same(ind.bollinger(d["close"]), ar.bollinger(d["close"]))
    same(ind.bollinger(d["close"], 10, 1.5), ar.bollinger(d["close"], 10, 1.5))


def test_true_range_and_atr():
    d = ohlc()
    pd.testing.assert_series_equal(ind.true_range(d["high"], d["low"], d["close"]),
                                   ar.true_range(d["high"], d["low"], d["close"]), atol=ATOL, rtol=0)
    pd.testing.assert_series_equal(ind.atr(d["high"], d["low"], d["close"], 14),
                                   ar.atr(d["high"], d["low"], d["close"], 14), atol=ATOL, rtol=0)


def test_dmi():
    d = ohlc()
    same(ind.dmi(d["high"], d["low"], d["close"]), ar.dmi(d["high"], d["low"], d["close"]))


def test_dmi_flat_prices_give_zero_dx():
    flat = pd.Series(np.full(60, 10.0))
    same(ind.dmi(flat, flat, flat), ar.dmi(flat, flat, flat))


def test_session_vwap_restarts_on_key_change():
    d = ohlc(300)
    key = pd.Series(np.repeat([1, 2, 3], 100), index=d.index)
    got = ind.session_vwap(d, key)
    pd.testing.assert_series_equal(got, ar.session_vwap(d, key), atol=ATOL, rtol=0)
    first_of_day2 = got.iloc[100]
    assert first_of_day2 == pytest.approx(d["vwap"].iloc[100])  # 새 세션의 첫 값은 그 봉의 vwap


def test_session_vwap_without_vwap_column_uses_typical_price():
    d = ohlc(50).drop(columns="vwap")
    key = pd.Series(np.zeros(50, dtype=int), index=d.index)
    pd.testing.assert_series_equal(ind.session_vwap(d, key), ar.session_vwap(d, key), atol=ATOL, rtol=0)


def test_ibs_series_and_scalar():
    d = ohlc()
    d.loc[d.index[3], "high"] = d.loc[d.index[3], "low"] = d.loc[d.index[3], "close"] = 10.0
    pd.testing.assert_series_equal(ind.ibs(d["high"], d["low"], d["close"]), ar.ibs(d["high"], d["low"], d["close"]),
                                   atol=ATOL, rtol=0)
    assert ind.ibs(10.0, 10.0, 10.0) == 0.5
    assert ind.ibs(11.0, 10.0, 10.25) == pytest.approx(0.25)


# ---- 미래 참조 검사: 자료를 t 에서 잘라도 t 시점 값이 같다 -------------------------

@pytest.mark.parametrize("cut", [50, 137, 399])
def test_no_lookahead(cut):
    d = ohlc()
    head = d.iloc[: cut + 1]
    key = pd.Series(np.repeat([1, 2, 3, 4], 100), index=d.index)
    cases = {
        "sma": lambda x: ind.sma(x["close"], 20),
        "ema": lambda x: ind.ema(x["close"], 20),
        "rsi": lambda x: ind.rsi(x["close"], 14),
        "macd": lambda x: ind.macd(x["close"])["hist"],
        "boll": lambda x: ind.bollinger(x["close"])["upper"],
        "atr": lambda x: ind.atr(x["high"], x["low"], x["close"]),
        "adx": lambda x: ind.dmi(x["high"], x["low"], x["close"])["adx"],
        "ibs": lambda x: ind.ibs(x["high"], x["low"], x["close"]),
    }
    for name, fn in cases.items():
        full, part = fn(d), fn(head)
        assert part.iloc[-1] == pytest.approx(full.iloc[cut], abs=ATOL, nan_ok=True), name
    assert ind.session_vwap(head, key.iloc[: cut + 1]).iloc[-1] == pytest.approx(
        ind.session_vwap(d, key).iloc[cut], abs=ATOL)


def test_inputs_not_modified():
    d = ohlc()
    before = d.copy(deep=True)
    ind.macd(d["close"]); ind.dmi(d["high"], d["low"], d["close"]); ind.session_vwap(d, pd.Series(0, index=d.index))
    pd.testing.assert_frame_equal(d, before)
