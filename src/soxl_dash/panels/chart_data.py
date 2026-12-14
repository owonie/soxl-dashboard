"""차트 화면에 필요한 지표, 기준선, 값 조회 표를 계산한다. 화면과 파일을 모른다.

지표는 선택한 세션 범위의 봉을 날짜를 넘어 이어 붙인 계열에서 계산한다. VWAP 만 거래일마다 새로 시작한다.
화면에 보이는 구간보다 앞선 봉(워밍업)에서부터 계산하고 보이는 구간만 돌려준다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from soxl_dash.config import ChartSettings
from soxl_dash.core import indicators as ind

KST = "Asia/Seoul"


@dataclass(frozen=True)
class Level:
    name: str
    price: float


@dataclass(frozen=True)
class ChartData:
    bars: pd.DataFrame
    sma: dict[int, pd.Series] = field(default_factory=dict)
    ema: dict[int, pd.Series] = field(default_factory=dict)
    vwap: pd.Series | None = None
    bollinger: pd.DataFrame | None = None
    rsi: pd.Series | None = None
    macd: pd.DataFrame | None = None
    levels: list[Level] = field(default_factory=list)
    cfg: ChartSettings = ChartSettings()
    volume: pd.Series | None = None  # 확정 봉의 거래량(잠정 봉은 NaN)

    @property
    def provisional_count(self) -> int:
        return int(self.bars["provisional"].sum()) if "provisional" in self.bars.columns else 0

    @property
    def last_confirmed(self) -> pd.Timestamp | None:
        b = self.bars[~self.bars["provisional"]] if "provisional" in self.bars.columns else self.bars
        return b.index[-1] if len(b) else None

    @property
    def last_provisional(self) -> pd.Timestamp | None:
        if self.provisional_count == 0:
            return None
        return self.bars[self.bars["provisional"]].index[-1]


def warmup_bars(cfg: ChartSettings) -> int:
    """보이는 구간보다 앞에서 더 읽어야 하는 봉 수: 켜진 지표 가운데 가장 긴 기간의 warmup_multiple 배."""
    periods = list(cfg.sma) + list(cfg.ema)
    if cfg.rsi_on:
        periods.append(cfg.rsi_n)
    if cfg.macd_on:
        periods.append(cfg.macd_slow + cfg.macd_signal)
    if cfg.bollinger_on:
        periods.append(cfg.bollinger_n)
    return cfg.warmup_multiple * max(periods, default=0)


def _vwap(bars: pd.DataFrame, anchor: str) -> pd.Series:
    key = bars["trading_date"]
    if anchor == "regular" and "session" in bars.columns:
        sub = bars[bars["session"] != "pre"]
        out = ind.session_vwap(sub, sub["trading_date"])
        return out.reindex(bars.index)
    return ind.session_vwap(bars, key)


def _levels(visible: pd.DataFrame, cfg: ChartSettings, daily: pd.DataFrame | None) -> list[Level]:
    if visible.empty:
        return []
    today = visible["trading_date"].iloc[-1]
    day = visible[visible["trading_date"] == today]
    out: list[Level] = []
    if cfg.prev_close and daily is not None and len(daily):
        before = daily[daily.index < today]
        if len(before):
            prev = before.iloc[-1]
            if today in daily.index:
                price = prev["close"] * prev["adj_factor"] / daily.loc[today, "adj_factor"]
            else:
                price = prev["close"]  # 오늘 일봉이 아직 없으면 분할이 없었다고 본다
            out.append(Level("전일 종가", float(price)))
    reg = day[day["session"] == "regular"] if "session" in day.columns else day
    if cfg.day_high_low and len(reg):
        out += [Level("당일 고가", float(reg["high"].max())), Level("당일 저가", float(reg["low"].min()))]
    pre = day[day["session"] == "pre"] if "session" in day.columns else day.iloc[0:0]
    if cfg.premarket_high_low and len(pre):
        out += [Level("프리 고가", float(pre["high"].max())), Level("프리 저가", float(pre["low"].min()))]
    return out


def compute_chart_data(
    bars: pd.DataFrame,
    visible_start: pd.Timestamp,
    cfg: ChartSettings,
    daily: pd.DataFrame | None = None,
    intraday: bool = True,
) -> ChartData:
    """bars: 워밍업을 포함한 선택 세션 범위의 봉(ET 인덱스, session, trading_date 열). daily: close, adj_factor 열의 일봉."""
    close = bars["close"]
    vis = bars.index >= visible_start

    def cut(x):
        return x[vis]

    smas = {n: cut(ind.sma(close, n)) for n in cfg.sma}
    emas = {n: cut(ind.ema(close, n)) for n in cfg.ema}
    visible = bars[vis]
    confirmed_only = bars[~bars["provisional"]] if "provisional" in bars.columns else bars
    volume = visible["volume"].where(~visible["provisional"]) if "provisional" in visible.columns else visible["volume"]
    return ChartData(
        volume=volume,
        bars=visible,
        sma=smas,
        ema=emas,
        vwap=cut(_vwap(confirmed_only, cfg.vwap_anchor).reindex(bars.index)) if cfg.vwap_on else None,
        bollinger=cut(ind.bollinger(close, cfg.bollinger_n, cfg.bollinger_k)) if cfg.bollinger_on else None,
        rsi=cut(ind.rsi(close, cfg.rsi_n)) if cfg.rsi_on else None,
        macd=cut(ind.macd(close, cfg.macd_fast, cfg.macd_slow, cfg.macd_signal)) if cfg.macd_on else None,
        levels=_levels(visible, cfg, daily) if intraday else [],
        cfg=cfg,
    )


def bar_value_table(data: ChartData, at: pd.Timestamp) -> pd.DataFrame:
    """at 이전(같은 시각 포함)의 마지막 봉의 값을 표로 만든다. attrs 에 KST, ET 시각을 담는다."""
    bars = data.bars
    pos = bars.index.searchsorted(at, side="right") - 1
    if pos < 0:
        raise ValueError("지정한 시각 이전에 봉이 없습니다")
    ts = bars.index[pos]
    row = bars.iloc[pos]
    items: list[tuple[str, float]] = [("시가", row["open"]), ("고가", row["high"]), ("저가", row["low"]),
                                      ("종가", row["close"]), ("거래량", row["volume"])]
    items += [(f"SMA {n}", s.iloc[pos]) for n, s in data.sma.items()]
    items += [(f"EMA {n}", s.iloc[pos]) for n, s in data.ema.items()]
    if data.vwap is not None:
        items.append(("VWAP", data.vwap.iloc[pos]))
    if data.bollinger is not None:
        b = data.bollinger.iloc[pos]
        items += [("볼린저 상단", b["upper"]), ("볼린저 중간", b["mid"]), ("볼린저 하단", b["lower"])]
    if data.rsi is not None:
        items.append((f"RSI({data.cfg.rsi_n})", data.rsi.iloc[pos]))
    if data.macd is not None:
        m = data.macd.iloc[pos]
        items += [("MACD", m["macd"]), ("MACD 시그널", m["signal"]), ("MACD 히스토그램", m["hist"])]
    table = pd.DataFrame({"항목": [n for n, _ in items], "값": [float(v) for _, v in items]})
    table.attrs["kst"] = f"{ts.tz_convert(KST):%Y-%m-%d %H:%M}"
    table.attrs["et"] = f"{ts:%Y-%m-%d %H:%M}"
    return table


def to_markdown(table: pd.DataFrame, symbol: str, timeframe: str) -> str:
    """관문 기록용 마크다운."""
    lines = [
        f"{symbol} {timeframe}봉 {table.attrs['kst']} KST ({table.attrs['et']} ET)",
        "",
        "| 항목 | 값 |",
        "|---|---|",
    ]
    for name, value in zip(table["항목"], table["값"]):
        text = "-" if np.isnan(value) else (f"{value:,.0f}" if name == "거래량" else f"{value:.4f}")
        lines.append(f"| {name} | {text} |")
    return "\n".join(lines)


_RANGE_DAYS = {"today": 1, "5d": 5, "20d": 20}


def resolve_range(trading_dates, choice: str, picked: pd.Timestamp | None = None) -> tuple[pd.Timestamp, pd.Timestamp]:
    """기간 선택을 (시작 거래일, 끝 거래일)로 바꾼다. 끝은 가진 자료의 마지막 거래일이다.

    "date" 는 고른 날짜 하루이고, 거래일이 아니면 그 앞의 가장 가까운 거래일로 맞춘다.
    """
    days = pd.DatetimeIndex(trading_dates).sort_values()
    if len(days) == 0:
        raise ValueError("거래일이 없습니다")
    if choice == "date":
        if picked is None:
            raise ValueError("날짜를 골라야 합니다")
        pos = max(days.searchsorted(pd.Timestamp(picked).normalize(), side="right") - 1, 0)
        return days[pos], days[pos]
    if choice not in _RANGE_DAYS:
        raise ValueError(f"알 수 없는 기간: {choice}")
    n = _RANGE_DAYS[choice]
    return days[max(len(days) - n, 0)], days[-1]


def needs_adjustment(daily_span: pd.DataFrame, threshold: float = 0.2) -> bool:
    """읽는 기간 안에 분할로 보이는 조정 계수의 큰 변화(기본 20% 초과)가 있으면 True. 배당 정도의 변화는 무시한다."""
    if len(daily_span) < 2:
        return False
    jump = daily_span["adj_factor"].pct_change().abs()
    return bool((jump > threshold).any())
