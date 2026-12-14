"""차트 컴포넌트를 부르는 유일한 파일. 다른 파일은 render(...) 만 쓴다.

Lightweight Charts 는 시간대 개념이 없고 받은 시각(Unix 초)을 UTC 로 그린다.
그래서 시각을 KST 벽시계 값으로 옮겨서 넘긴다. ET 는 값 조회 표(요구사항 7)에서 보여 준다.
이 컴포넌트에는 커서 툴팁이 없다(docs/gates/chart-spike.md).
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from lightweight_charts_v5 import lightweight_charts_v5_component as _component

DISPLAY_TZ = "Asia/Seoul"
LINE_STYLES = {"solid": 0, "dotted": 1, "dashed": 2, "large_dashed": 3, "sparse_dotted": 4}
SESSION_FILL = {"pre": "rgba(255, 212, 59, 0.06)", "after": "rgba(132, 94, 247, 0.07)"}

# 눈이 편하도록 어두운 배경과 채도를 낮춘 색을 기본으로 한다. 상승 빨강, 하락 파랑은 유지한다.
THEMES = {
    "dark": {"background": "#16181d", "text": "#b4bac4", "grid": "rgba(180, 186, 196, 0.07)", "border": "#2a2e36"},
    "light": {"background": "#ffffff", "text": "#495057", "grid": "rgba(73, 80, 87, 0.08)", "border": "#dee2e6"},
}


@dataclass(frozen=True)
class ChartOptions:
    up_color: str = "#ef6b6b"      # 한국식: 상승 빨강 (어두운 배경에서 눈부시지 않게 채도를 낮춤)
    down_color: str = "#5b9bd5"    # 하락 파랑
    theme: str = "dark"            # "dark" | "light"
    show_sessions: bool = True
    include_overnight: bool = False
    price_height: int = 460
    zoom_level: int = 200
    key: str = "chart"


@dataclass(frozen=True)
class Overlay:
    name: str
    series: pd.Series
    color: str
    width: int = 1


@dataclass(frozen=True)
class PaneSeries:
    name: str
    kind: str                        # "Line" | "Histogram"
    series: pd.Series
    color: str | None = None
    coloring: str = "direction"      # Histogram 이고 color 가 없을 때: "direction"(봉 방향) | "sign"(값의 부호)


@dataclass(frozen=True)
class Pane:
    name: str
    series: Sequence[PaneSeries] = field(default_factory=list)
    height: int = 120


@dataclass(frozen=True)
class HLine:
    name: str
    price: float
    color: str
    style: str = "dashed"


@dataclass(frozen=True)
class Marker:
    time: pd.Timestamp
    text: str
    color: str = "#495057"
    position: str = "aboveBar"
    shape: str = "circle"


PROVISIONAL_ALPHA = 0.45
_EPOCH = pd.Timestamp("1970-01-01")


def _rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r}, {g}, {b}, {alpha})"


def _kst_seconds(index: pd.DatetimeIndex) -> np.ndarray:
    naive = index.tz_convert(DISPLAY_TZ).tz_localize(None)
    return np.asarray((naive - _EPOCH) // pd.Timedelta(seconds=1), dtype="int64")


def _records(times: np.ndarray, values: pd.Series, extra: dict | None = None) -> list[dict]:
    out = []
    for t, v in zip(times, values.to_numpy(dtype=float)):
        if np.isnan(v):
            continue
        rec = {"time": int(t), "value": float(v)}
        if extra:
            rec.update(extra)
        out.append(rec)
    return out


def _session_rectangles(bars: pd.DataFrame, times: np.ndarray) -> list[dict]:
    if "session" not in bars.columns or bars.empty:
        return []
    lo, hi = float(bars["low"].min()), float(bars["high"].max())
    pad = max(hi - lo, 1e-6) * 0.05
    sessions = bars["session"].to_numpy()
    rects, i = [], 0
    while i < len(sessions):
        j = i
        while j + 1 < len(sessions) and sessions[j + 1] == sessions[i]:
            j += 1
        if sessions[i] in SESSION_FILL:
            rects.append({"startTime": int(times[i]), "endTime": int(times[j]),
                          "startPrice": lo - pad, "endPrice": hi + pad,
                          "fillColor": SESSION_FILL[sessions[i]], "borderWidth": 0})
        i = j + 1
    return rects


def to_component_charts(
    bars: pd.DataFrame,
    overlays: Sequence[Overlay] = (),
    panes: Sequence[Pane] = (),
    lines: Sequence[HLine] = (),
    markers: Sequence[Marker] = (),
    options: ChartOptions | None = None,
) -> list[dict]:
    """component 에 넘길 설정을 만든다. 순수 함수라서 streamlit 없이 시험할 수 있다."""
    opt = options or ChartOptions()
    if "session" in bars.columns and not opt.include_overnight:
        bars = bars[bars["session"] != "overnight"]
    times = _kst_seconds(bars.index) if len(bars) else np.array([], dtype="int64")
    prov = bars["provisional"].to_numpy() if "provisional" in bars.columns else np.zeros(len(bars), dtype=bool)
    candles = []
    for t, o, h, l, c, p in zip(times, bars["open"], bars["high"], bars["low"], bars["close"], prov):
        rec = {"time": int(t), "open": float(o), "high": float(h), "low": float(l), "close": float(c)}
        if p:  # 잠정(IEX) 봉은 같은 색을 낮은 투명도로 그린다
            color = _rgba(opt.up_color if c >= o else opt.down_color, PROVISIONAL_ALPHA)
            rec.update({"color": color, "borderColor": color, "wickColor": color})
        candles.append(rec)
    candle_series: dict = {
        "type": "Candlestick",
        "data": candles,
        "options": {
            "upColor": opt.up_color, "downColor": opt.down_color,
            "borderUpColor": opt.up_color, "borderDownColor": opt.down_color,
            "wickUpColor": opt.up_color, "wickDownColor": opt.down_color,
            "priceLineVisible": False,
        },
    }
    if opt.show_sessions:
        candle_series["rectangles"] = _session_rectangles(bars, times)
    if markers:
        candle_series["markers"] = [
            {"time": int(_kst_seconds(pd.DatetimeIndex([m.time]))[0]), "position": m.position,
             "color": m.color, "shape": m.shape, "text": m.text}
            for m in markers
        ]
    price_series = [candle_series]
    for ov in overlays:
        s = ov.series.reindex(bars.index)
        price_series.append({
            "type": "Line", "data": _records(times, s),
            "options": {"color": ov.color, "lineWidth": ov.width, "title": ov.name, "lastValueVisible": True,
                        "priceLineVisible": False, "crosshairMarkerVisible": False},
        })
    for ln in lines:
        span = [int(times[0]), int(times[-1])] if len(times) else []
        price_series.append({
            "type": "Line",
            "data": [{"time": t, "value": float(ln.price)} for t in span],
            "options": {"color": ln.color, "lineWidth": 1, "lineStyle": LINE_STYLES[ln.style], "title": ln.name,
                        "lastValueVisible": True, "priceLineVisible": False, "crosshairMarkerVisible": False},
        })
    th = THEMES[opt.theme]
    chart_options = {
        "layout": {"background": {"type": "solid", "color": th["background"]}, "textColor": th["text"],
                   "fontSize": 13, "attributionLogo": True},
        "grid": {"vertLines": {"color": th["grid"]}, "horzLines": {"color": th["grid"]}},
        "rightPriceScale": {"borderColor": th["border"]},
        "timeScale": {"timeVisible": True, "secondsVisible": False, "borderColor": th["border"]},
    }
    result = [{"chart": chart_options, "series": price_series, "height": opt.price_height}]

    up = (bars["close"] >= bars["open"]).to_numpy()
    for pane in panes:
        series_specs = []
        for ps in pane.series:
            s = ps.series.reindex(bars.index)
            if ps.kind == "Histogram" and ps.color is None:
                values = s.to_numpy(dtype=float)
                if ps.coloring == "sign":
                    colors = np.where(values >= 0, opt.up_color, opt.down_color)
                else:
                    colors = np.where(up, opt.up_color, opt.down_color)
                data = [{"time": int(t), "value": float(v), "color": str(c)}
                        for t, v, c in zip(times, values, colors) if not np.isnan(v)]
                options_ = {"title": ps.name, "priceLineVisible": False, "lastValueVisible": False}
            else:
                data = _records(times, s)
                options_ = {"title": ps.name, "priceLineVisible": False, "lastValueVisible": True}
                if ps.color:
                    options_["color"] = ps.color
            series_specs.append({"type": ps.kind, "data": data, "options": options_})
        result.append({"chart": chart_options, "series": series_specs, "height": pane.height, "title": pane.name})
    return result


def render(
    bars: pd.DataFrame,
    overlays: Sequence[Overlay] = (),
    panes: Sequence[Pane] = (),
    lines: Sequence[HLine] = (),
    markers: Sequence[Marker] = (),
    options: ChartOptions | None = None,
):
    """차트를 그린다. 같은 key 로 다시 부르면 컴포넌트가 확대·이동 상태를 유지하며 제자리에서 갱신한다."""
    opt = options or ChartOptions()
    charts = to_component_charts(bars, overlays, panes, lines, markers, opt)
    return _component(
        name=opt.key,
        charts=charts,
        height=sum(c["height"] for c in charts),
        zoom_level=opt.zoom_level,
        configure_time_scale=True,
        key=opt.key,
    )
