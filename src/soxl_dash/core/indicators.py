"""지표. 공식은 docs/algorithms.md 2절, 동작 기준은 reference/algorithms_reference.py 이다.

모든 함수는 입력을 바꾸지 않고, 봉 i의 값은 봉 i까지의 자료만 쓴다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(x: pd.Series, n: int) -> pd.Series:
    """단순이동평균. 처음 n-1개는 NaN."""
    return x.rolling(n, min_periods=n).mean()


def ema(x: pd.Series, n: int) -> pd.Series:
    """지수이동평균. alpha = 2/(n+1), 첫 값으로 시작한다."""
    return x.ewm(span=n, adjust=False, min_periods=1).mean()


def rma(x: pd.Series, n: int) -> pd.Series:
    """Wilder 평활. alpha = 1/n, 처음 n개 유효값의 단순평균으로 시작한다.

    첫 유효값 이후에는 결측이 없다고 가정한다.
    """
    arr = x.to_numpy(dtype=float)
    out = np.full(len(arr), np.nan)
    valid = np.flatnonzero(~np.isnan(arr))
    if len(valid) < n:
        return pd.Series(out, index=x.index)
    seed_end = valid[0] + n
    tail = arr[seed_end - 1:].copy()
    tail[0] = arr[valid[0]:seed_end].mean()
    out[seed_end - 1:] = pd.Series(tail).ewm(alpha=1.0 / n, adjust=False).mean().to_numpy()
    return pd.Series(out, index=x.index)


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """Wilder RSI. 평균 하락폭이 0이면 100."""
    d = close.diff()
    avg_gain = rma(d.clip(lower=0.0), n)
    avg_loss = rma((-d).clip(lower=0.0), n)
    out = 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
    out[(avg_loss == 0) & avg_gain.notna()] = 100.0
    return out


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = ema(line, signal)
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    """볼린저 밴드. 표준편차는 모집단(ddof=0) 기준."""
    mid = sma(close, n)
    sd = close.rolling(n, min_periods=n).std(ddof=0)
    return pd.DataFrame({"mid": mid, "upper": mid + k * sd, "lower": mid - k * sd})


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    """TR = max(H-L, |H-전봉C|, |L-전봉C|). 첫 봉은 H-L."""
    pc = close.shift(1)
    return pd.concat([high - low, (high - pc).abs(), (low - pc).abs()], axis=1).max(axis=1)


def atr(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> pd.Series:
    return rma(true_range(high, low, close), n)


def dmi(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> pd.DataFrame:
    """+DI, -DI, ADX (Wilder)."""
    up = high.diff()
    dn = -low.diff()
    plus_dm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=high.index)
    minus_dm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=high.index)
    tr = true_range(high, low, close)
    plus_dm.iloc[0] = np.nan
    minus_dm.iloc[0] = np.nan
    tr.iloc[0] = np.nan  # 세 평활이 같은 봉에서 시작하도록 맞춘다
    tr_s = rma(tr, n)
    plus_di = 100.0 * rma(plus_dm, n) / tr_s
    minus_di = 100.0 * rma(minus_dm, n) / tr_s
    denom = plus_di + minus_di
    dx = 100.0 * (plus_di - minus_di).abs() / denom
    dx[denom == 0] = 0.0
    return pd.DataFrame({"plus_di": plus_di, "minus_di": minus_di, "adx": rma(dx, n)})


def session_vwap(bars: pd.DataFrame, key: pd.Series) -> pd.Series:
    """key 가 바뀔 때마다 누적을 다시 시작하는 VWAP. 봉 대표가는 vwap 열, 없으면 (H+L+C)/3."""
    px = bars["vwap"] if "vwap" in bars.columns else (bars["high"] + bars["low"] + bars["close"]) / 3.0
    pv = (px * bars["volume"]).groupby(key).cumsum()
    vv = bars["volume"].groupby(key).cumsum()
    return pv / vv


def ibs(high, low, close):
    """Internal Bar Strength = (C-L)/(H-L). 고가와 저가가 같으면 0.5."""
    rng = high - low
    if isinstance(rng, pd.Series):
        out = (close - low) / rng.where(rng != 0)
        return out.fillna(0.5).where(rng.notna())
    return 0.5 if rng == 0 else (close - low) / rng
