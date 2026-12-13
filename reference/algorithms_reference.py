"""SOXL·SOXS 대시보드 알고리즘 참조 구현 (정답지).

제품 코드가 아니다. src/ 아래 구현이 같은 입력에서 같은 출력을 내는지 대조하는 기준이다.
의존성은 numpy, pandas, 표준 라이브러리뿐이다. 속도보다 읽기 쉬움을 우선했다.

봉 데이터 규약
- 인덱스: 봉 시작 시각, America/New_York tz-aware DatetimeIndex, 오름차순, 중복 없음
- 열: open, high, low, close, volume, vwap, trade_count (alpaca-py .df 와 같은 이름)
- 체결이 없던 분은 봉이 없다. 가짜 봉을 채워 넣지 않는다.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import combinations
from statistics import NormalDist

import numpy as np
import pandas as pd

_N = NormalDist()
EULER_GAMMA = 0.5772156649015329

# ---------------------------------------------------------------------------
# 1. 세션과 리샘플
# ---------------------------------------------------------------------------

PRE_OPEN_MIN = 4 * 60          # 04:00 ET
REGULAR_OPEN_MIN = 9 * 60 + 30  # 09:30 ET
REGULAR_CLOSE_MIN = 16 * 60     # 16:00 ET (조기 폐장일은 13:00)
AFTER_END_MIN = 20 * 60         # 20:00 ET (조기 폐장일은 17:00)


def session_labels(
    index_et: pd.DatetimeIndex,
    regular_close_min: int = REGULAR_CLOSE_MIN,
    after_end_min: int = AFTER_END_MIN,
) -> np.ndarray:
    """봉 시작 시각(ET)으로 세션을 붙인다: pre / regular / after / overnight.

    조기 폐장일은 캘린더에서 읽은 마감 시각을 regular_close_min, after_end_min 으로 넘긴다.
    """
    m = index_et.hour * 60 + index_et.minute
    return np.select(
        [
            (m >= PRE_OPEN_MIN) & (m < REGULAR_OPEN_MIN),
            (m >= REGULAR_OPEN_MIN) & (m < regular_close_min),
            (m >= regular_close_min) & (m < after_end_min),
        ],
        ["pre", "regular", "after"],
        default="overnight",
    )


def resample_bars(bars: pd.DataFrame, minutes: int, regular_close_min: int = REGULAR_CLOSE_MIN) -> pd.DataFrame:
    """1분봉을 N분봉으로 묶는다. 세션 경계를 넘는 봉을 만들지 않는다.

    bars 에는 trading_date, session 열이 있어야 한다. 각 세션의 시작 시각을 기준점으로 삼으므로
    정규장 60분봉은 09:30, 10:30, ... 15:30(30분짜리)으로 끊긴다.
    거래량 가중 평균가는 sum(vwap*volume)/sum(volume) 으로 다시 계산한다.
    """
    anchor_map = {"pre": PRE_OPEN_MIN, "regular": REGULAR_OPEN_MIN, "after": regular_close_min}
    df = bars[bars["session"].isin(list(anchor_map))].copy()
    minute_of_day = df.index.hour * 60 + df.index.minute
    anchor = df["session"].map(anchor_map).to_numpy()
    bucket = (minute_of_day - anchor) // minutes
    start_min = anchor + bucket * minutes
    df["bar_start"] = df.index.normalize() + pd.to_timedelta(start_min, unit="m")
    df["_pv"] = df["vwap"] * df["volume"]
    out = df.groupby("bar_start", sort=True).agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
        trade_count=("trade_count", "sum"),
        _pv=("_pv", "sum"),
        trading_date=("trading_date", "first"),
        session=("session", "first"),
    )
    out["vwap"] = out["_pv"] / out["volume"]
    out.index.name = bars.index.name
    return out.drop(columns="_pv")


# ---------------------------------------------------------------------------
# 2. 지표
# ---------------------------------------------------------------------------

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
    start = valid[0]
    seed_end = start + n
    out[seed_end - 1] = arr[start:seed_end].mean()
    for i in range(seed_end, len(arr)):
        out[i] = (out[i - 1] * (n - 1) + arr[i]) / n
    return pd.Series(out, index=x.index)


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """Wilder RSI. 평균 하락폭이 0이면 100."""
    d = close.diff()
    gain = d.clip(lower=0.0)
    loss = (-d).clip(lower=0.0)
    avg_gain = rma(gain, n)
    avg_loss = rma(loss, n)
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
    dx[(denom == 0)] = 0.0
    return pd.DataFrame({"plus_di": plus_di, "minus_di": minus_di, "adx": rma(dx, n)})


def session_vwap(bars: pd.DataFrame, key: pd.Series) -> pd.Series:
    """세션 기준 VWAP. key 가 바뀔 때마다 누적을 다시 시작한다.

    봉의 vwap 열이 있으면 그것을, 없으면 (H+L+C)/3 을 봉 대표가로 쓴다.
    """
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


# ---------------------------------------------------------------------------
# 3. 비용
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CostModel:
    """편도 수수료, 스프레드, 매도 수수료. 기본값은 카카오페이증권 온라인 기준 가정."""
    commission_rate: float = 0.001     # 편도 0.1%
    min_commission: float = 0.01       # 주문당 최소 USD
    sec_fee_rate: float = 0.0000206    # 매도 금액 대비 0.00206%
    tick: float = 0.01                 # 최소 호가 단위 USD
    half_spread_ticks: float = 0.5     # 편도 스프레드 비용 = 반 틱
    slippage_rate: float = 0.0         # 추가 슬리피지(편도, 비율)
    cost_multiplier: float = 1.0       # 스트레스 테스트용 (2.0 = 비용 2배)


def net_return(entry_raw: float, exit_raw: float, shares: int, cost: CostModel = CostModel()) -> float:
    """원시(비조정) 가격으로 왕복 순수익률을 구한다. 분모는 매수 금액."""
    k = cost.cost_multiplier
    half = cost.half_spread_ticks * cost.tick * k
    buy_px = entry_raw * (1 + cost.slippage_rate * k) + half
    sell_px = exit_raw * (1 - cost.slippage_rate * k) - half
    buy_amt = shares * buy_px
    sell_amt = shares * sell_px
    buy_fee = max(cost.min_commission, cost.commission_rate * buy_amt) * k
    sell_fee = max(cost.min_commission, cost.commission_rate * sell_amt) * k + cost.sec_fee_rate * sell_amt * k
    return (sell_amt - sell_fee - buy_amt - buy_fee) / buy_amt


def breakeven_win_rate(tp: float, sl: float, cost: float) -> float:
    """익절 tp, 손절 sl, 왕복 비용 cost(모두 비율)일 때 손익분기 승률."""
    return (sl + cost) / (tp + sl)


# ---------------------------------------------------------------------------
# 4. 브래킷(익절·손절) 첫 도달 시뮬레이션
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BracketResult:
    outcome: str        # "TP" | "SL" | "TIME"
    exit_index: int     # 청산이 일어난 봉의 위치
    exit_price: float
    gross_return: float


def simulate_bracket(
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    entry_i: int,
    last_i: int,
    tp: float,
    sl: float,
    sl_fill: str = "level",
) -> BracketResult:
    """entry_i 봉의 시가에 매수하고 last_i 봉까지 익절·손절 중 먼저 닿는 쪽으로 청산한다.

    봉 안에서의 순서 규칙
    1) 시가가 손절가 이하(갭 하락)면 시가에 손절
    2) 시가가 익절가 이상(갭 상승)이면 시가에 익절 (지정가 매도는 더 좋은 값에 체결)
    3) 저가가 손절가 이하면 손절. 같은 봉에서 고가가 익절가에 닿았어도 손절을 먼저로 본다(보수적)
    4) 고가가 익절가 이상이면 익절가에 익절
    끝까지 닿지 않으면 last_i 봉 종가에 시간 청산.

    sl_fill="level": 손절가에 체결 (낙관)
    sl_fill="next_open": 손절을 손으로 누르는 지연을 반영해 다음 봉 시가에 체결 (기본 스트레스)
    """
    entry = float(open_[entry_i])
    tp_px = entry * (1 + tp)
    sl_px = entry * (1 - sl)
    for i in range(entry_i, last_i + 1):
        o, h, l = float(open_[i]), float(high[i]), float(low[i])
        if i > entry_i and o <= sl_px:
            return BracketResult("SL", i, o, o / entry - 1)
        if i > entry_i and o >= tp_px:
            return BracketResult("TP", i, o, o / entry - 1)
        if l <= sl_px:
            if sl_fill == "next_open" and i < last_i:
                px = float(open_[i + 1])
                return BracketResult("SL", i + 1, px, px / entry - 1)
            if sl_fill == "next_open":
                px = float(close[i])
                return BracketResult("SL", i, px, px / entry - 1)
            return BracketResult("SL", i, sl_px, sl_px / entry - 1)
        if h >= tp_px:
            return BracketResult("TP", i, tp_px, tp_px / entry - 1)
    px = float(close[last_i])
    return BracketResult("TIME", last_i, px, px / entry - 1)


# ---------------------------------------------------------------------------
# 5. 조건부 표, 신뢰구간, 부트스트랩
# ---------------------------------------------------------------------------

def wilson_interval(k: int, n: int, conf: float = 0.95) -> tuple[float, float]:
    """비율의 Wilson 신뢰구간."""
    if n == 0:
        return (float("nan"), float("nan"))
    z = _N.inv_cdf(1 - (1 - conf) / 2)
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (center - half, center + half)


def conditional_table(labels: pd.Series, outcome: pd.Series, conf: float = 0.95) -> pd.DataFrame:
    """조건(labels)별로 결과(outcome, 수익률)의 표본 수·평균·승률·구간을 만든다.

    모든 패널의 통계 표가 이 형태를 따른다: 표본 수 n 을 반드시 함께 보여 준다.
    """
    rows = []
    for name, g in outcome.groupby(labels):
        g = g.dropna()
        n = len(g)
        wins = int((g > 0).sum())
        lo, hi = wilson_interval(wins, n, conf)
        sd = g.std(ddof=1) if n > 1 else float("nan")
        rows.append(
            {
                "label": name,
                "n": n,
                "mean": g.mean() if n else float("nan"),
                "median": g.median() if n else float("nan"),
                "win_rate": wins / n if n else float("nan"),
                "win_lo": lo,
                "win_hi": hi,
                "t_stat": g.mean() / (sd / math.sqrt(n)) if n > 1 and sd > 0 else float("nan"),
            }
        )
    return pd.DataFrame(rows).set_index("label")


def stationary_bootstrap_indices(n: int, mean_block: float, n_boot: int, rng: np.random.Generator) -> np.ndarray:
    """Politis-Romano 정상 부트스트랩의 인덱스. 평균 블록 길이 mean_block."""
    p = 1.0 / mean_block
    idx = np.empty((n_boot, n), dtype=np.int64)
    idx[:, 0] = rng.integers(0, n, n_boot)
    restart = rng.random((n_boot, n)) < p
    fresh = rng.integers(0, n, (n_boot, n))
    for t in range(1, n):
        idx[:, t] = np.where(restart[:, t], fresh[:, t], (idx[:, t - 1] + 1) % n)
    return idx


def bootstrap_mean_ci(
    x: np.ndarray, mean_block: float = 10.0, n_boot: int = 5000, conf: float = 0.95, seed: int = 0
) -> tuple[float, float]:
    """일별 수익률 평균의 부트스트랩 신뢰구간(백분위)."""
    x = np.asarray(x, dtype=float)
    rng = np.random.default_rng(seed)
    idx = stationary_bootstrap_indices(len(x), mean_block, n_boot, rng)
    means = x[idx].mean(axis=1)
    a = (1 - conf) / 2
    return (float(np.quantile(means, a)), float(np.quantile(means, 1 - a)))


# ---------------------------------------------------------------------------
# 6. 무작위 진입 기준선 (B3)
# ---------------------------------------------------------------------------

def random_benchmark(
    strategy_returns: np.ndarray,
    pools: list[np.ndarray],
    n_draws: int = 10_000,
    seed: int = 0,
) -> dict:
    """전략의 평균 순수익률을 '조건을 맞춘 무작위 진입'의 분포와 비교한다.

    strategy_returns[k]: k번째 거래의 순수익률
    pools[k]: k번째 거래와 같은 종목·같은 진입 시각대·같은 보유 시간·같은 청산 규칙으로
              모든 거래일에 진입했을 때의 순수익률 배열
    p값 = (1 + 무작위 평균이 전략 평균 이상인 횟수) / (1 + n_draws)  (단측)
    """
    rng = np.random.default_rng(seed)
    sums = np.zeros(n_draws)
    for pool in pools:
        sums += rng.choice(np.asarray(pool, dtype=float), size=n_draws, replace=True)
    rand_means = sums / len(pools)
    obs = float(np.mean(strategy_returns))
    p = (1 + int((rand_means >= obs).sum())) / (1 + n_draws)
    return {
        "strategy_mean": obs,
        "random_mean": float(rand_means.mean()),
        "random_std": float(rand_means.std(ddof=1)),
        "percentile": float((rand_means < obs).mean()),
        "p_value": p,
    }


# ---------------------------------------------------------------------------
# 7. 샤프, DSR, PBO
# ---------------------------------------------------------------------------

def sharpe(returns: np.ndarray, periods_per_year: int | None = None) -> float:
    """기간당 샤프. periods_per_year 를 주면 연율화한다."""
    r = np.asarray(returns, dtype=float)
    sd = r.std(ddof=1)
    if sd == 0:
        return float("nan")
    s = r.mean() / sd
    return s * math.sqrt(periods_per_year) if periods_per_year else s


def expected_max_sharpe(n_trials: int, var_sr: float) -> float:
    """N번 시도했을 때 진짜 샤프가 0이어도 기대되는 최대 샤프(기간당)."""
    if n_trials <= 1:
        return 0.0
    a = _N.inv_cdf(1 - 1.0 / n_trials)
    b = _N.inv_cdf(1 - 1.0 / (n_trials * math.e))
    return math.sqrt(var_sr) * ((1 - EULER_GAMMA) * a + EULER_GAMMA * b)


def probabilistic_sharpe(sr: float, sr_benchmark: float, n_obs: int, skew: float, kurt: float) -> float:
    """PSR: 관측 샤프(기간당)가 기준 샤프보다 클 확률. kurt 는 초과가 아닌 첨도(정규 = 3)."""
    denom = math.sqrt(max(1e-12, 1 - skew * sr + (kurt - 1) / 4.0 * sr * sr))
    return _N.cdf((sr - sr_benchmark) * math.sqrt(n_obs - 1) / denom)


def deflated_sharpe(returns: np.ndarray, n_trials: int, var_sr_trials: float) -> float:
    """DSR. var_sr_trials 는 시도한 전략들의 기간당 샤프의 분산."""
    r = pd.Series(np.asarray(returns, dtype=float))
    sr = sharpe(r.to_numpy())
    sr0 = expected_max_sharpe(n_trials, var_sr_trials)
    return probabilistic_sharpe(sr, sr0, len(r), float(r.skew()), float(r.kurt()) + 3.0)


def pbo_cscv(returns_matrix: np.ndarray, n_blocks: int = 16) -> dict:
    """CSCV 로 백테스트 과최적화 확률(PBO)을 구한다.

    returns_matrix: (기간 T) x (전략 설정 N). 블록 절반을 표본 내, 나머지를 표본 외로 두는
    모든 조합에서, 표본 내 1등 설정의 표본 외 상대 순위가 중앙값 이하인 비율이 PBO.
    모든 설정이 잡음이면 평균 0.5 근처지만 자료 하나에서는 0.2~0.9 까지 흔들린다.
    진짜 우위가 있는 설정이 섞여 있으면 0 에 가깝다.
    """
    M = np.asarray(returns_matrix, dtype=float)
    T, N = M.shape
    T = (T // n_blocks) * n_blocks
    M = M[:T]
    size = T // n_blocks
    blocks = M.reshape(n_blocks, size, N)
    s1 = blocks.sum(axis=1)            # 블록별 합
    s2 = (blocks ** 2).sum(axis=1)     # 블록별 제곱합
    tot1, tot2 = s1.sum(axis=0), s2.sum(axis=0)
    n_half = size * (n_blocks // 2)

    def _sr(sum1, sum2, n):
        mean = sum1 / n
        var = (sum2 - n * mean * mean) / (n - 1)
        return mean / np.sqrt(np.maximum(var, 1e-18))

    logits = []
    for combo in combinations(range(n_blocks), n_blocks // 2):
        idx = list(combo)
        is1, is2 = s1[idx].sum(axis=0), s2[idx].sum(axis=0)
        sr_is = _sr(is1, is2, n_half)
        sr_oos = _sr(tot1 - is1, tot2 - is2, T - n_half)
        best = int(np.argmax(sr_is))
        rank = int((sr_oos < sr_oos[best]).sum()) + 1
        w = rank / (N + 1)
        logits.append(math.log(w / (1 - w)))
    logits = np.array(logits)
    return {"pbo": float((logits <= 0).mean()), "n_combinations": len(logits), "logits": logits}


# ---------------------------------------------------------------------------
# 8. 검출력
# ---------------------------------------------------------------------------

def min_detectable_sharpe(years: float, z_alpha: float = 1.96, power: float = 0.5) -> float:
    """years 년 일별 자료로 검출 가능한 최소 연율 샤프 = (z_alpha + z_power)/sqrt(years)."""
    return (z_alpha + _N.inv_cdf(power)) / math.sqrt(years)


def n_for_hit_rate(p1: float, p0: float = 0.5, z_alpha: float = 1.96, power: float = 0.8) -> int:
    """적중률 p1 을 기준 p0 와 구별하는 데 필요한 판단 횟수."""
    zb = _N.inv_cdf(power)
    num = z_alpha * math.sqrt(p0 * (1 - p0)) + zb * math.sqrt(p1 * (1 - p1))
    return math.ceil((num / (p1 - p0)) ** 2)


# ---------------------------------------------------------------------------
# 9. 레버리지 ETF 재조정, 국면
# ---------------------------------------------------------------------------

def letf_rebalance_fraction(leverage: float, index_return: float) -> float:
    """기초지수가 index_return 만큼 움직인 날, 장 마감 재조정 규모(순자산 대비).

    L(L-1)r. 부호가 양수면 매수, 음수면 매도. +3배는 1%당 6%, -3배는 1%당 12%.
    """
    return leverage * (leverage - 1) * index_return


def regime_labels(daily_close: pd.Series, trend_n: int = 20, vol_n: int = 20, lookback: int = 252) -> pd.DataFrame:
    """그날 장이 열리기 전에 알 수 있는 정보만으로 국면을 붙인다.

    추세: 전일 종가가 전일 기준 trend_n 일 평균보다 위면 up, 아니면 down
    변동성: 전일 기준 vol_n 일 실현변동성이 직전 lookback 일 분포의 하위/중간/상위 3분위 중 어디인지
    """
    prev_close = daily_close.shift(1)
    prev_ma = sma(daily_close, trend_n).shift(1)
    trend = pd.Series(np.where(prev_close > prev_ma, "up", "down"), index=daily_close.index)
    trend[prev_ma.isna()] = None

    logret = np.log(daily_close).diff()
    rv = (logret.rolling(vol_n, min_periods=vol_n).std(ddof=1) * math.sqrt(252)).shift(1)

    def _pct(w: np.ndarray) -> float:
        return float((w[:-1] < w[-1]).mean())

    pct = rv.rolling(lookback + 1, min_periods=lookback + 1).apply(_pct, raw=True)
    vol = pd.Series(
        np.select([pct < 1 / 3, pct < 2 / 3, pct >= 2 / 3], ["low", "mid", "high"], default=None),
        index=daily_close.index,
    )
    vol[pct.isna()] = None
    return pd.DataFrame({"trend": trend, "vol": vol, "rv": rv, "rv_pct": pct})
