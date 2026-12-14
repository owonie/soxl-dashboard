"""계산 결과(ChartData, BracketPlan)를 chart.render 의 입력으로 바꾼다. 계산은 하지 않는다."""
from __future__ import annotations

from soxl_dash.panels.bracket import BracketPlan
from soxl_dash.panels.chart_data import ChartData
from soxl_dash.ui.chart import HLine, Overlay, Pane, PaneSeries

SMA_COLORS = ["#e8b04a", "#6fcf97", "#a78bfa", "#74c0fc", "#f783ac"]
EMA_COLORS = ["#ffa94d", "#63e6be"]
VWAP_COLOR = "#f783ac"
BOLL_COLOR = "rgba(160, 170, 185, 0.8)"
LEVEL_COLORS = {"전일 종가": "#adb5bd", "당일 고가": "#d0a85c", "당일 저가": "#d0a85c",
                "프리 고가": "#8f7cc4", "프리 저가": "#8f7cc4"}


def build_inputs(data: ChartData, plan: BracketPlan | None = None, volume_on: bool = True):
    cfg = data.cfg
    overlays: list[Overlay] = []
    for i, (n, s) in enumerate(data.sma.items()):
        overlays.append(Overlay(f"SMA {n}", s, SMA_COLORS[i % len(SMA_COLORS)]))
    for i, (n, s) in enumerate(data.ema.items()):
        overlays.append(Overlay(f"EMA {n}", s, EMA_COLORS[i % len(EMA_COLORS)]))
    if data.vwap is not None:
        overlays.append(Overlay("VWAP", data.vwap, VWAP_COLOR, 2))
    if data.bollinger is not None:
        for col, name in (("upper", "볼린저 상단"), ("mid", "볼린저 중간"), ("lower", "볼린저 하단")):
            overlays.append(Overlay(name, data.bollinger[col], BOLL_COLOR))
    panes: list[Pane] = []
    if volume_on:
        panes.append(Pane("거래량", [PaneSeries("거래량", "Histogram", data.volume if data.volume is not None else data.bars["volume"])], 110))
    if data.rsi is not None:
        panes.append(Pane(f"RSI({cfg.rsi_n})", [PaneSeries("RSI", "Line", data.rsi, "#a78bfa")], 110))
    if data.macd is not None:
        panes.append(Pane(f"MACD({cfg.macd_fast},{cfg.macd_slow},{cfg.macd_signal})", [
            PaneSeries("히스토그램", "Histogram", data.macd["hist"], coloring="sign"),
            PaneSeries("MACD", "Line", data.macd["macd"], "#74c0fc"),
            PaneSeries("시그널", "Line", data.macd["signal"], "#e8b04a"),
        ], 130))
    lines = [HLine(f"{lv.name}", lv.price, LEVEL_COLORS.get(lv.name, "#adb5bd"), "dotted") for lv in data.levels]
    if plan is not None:
        lines.append(HLine("진입가", plan.entry, "#ced4da", "solid"))
        lines.append(HLine(f"손절 -{plan.stop * 100:.1f}%", plan.stop_price, "#5b9bd5", "dashed"))
        for tp in plan.take_profits:
            lines.append(HLine(f"익절 +{tp.pct * 100:g}%", tp.price, "#ef6b6b", "dashed"))
    return overlays, panes, lines
