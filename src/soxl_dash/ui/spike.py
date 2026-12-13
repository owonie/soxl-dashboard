"""차트 컴포넌트 시험 화면 (요구사항 1). 합성 자료만 쓴다. 본 화면이 아니다.

실행: uv run streamlit run src/soxl_dash/ui/spike.py
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from soxl_dash.core import indicators as ind
from soxl_dash.core.resample import resample_bars
from soxl_dash.core.sessions import assign_sessions, assign_trading_date, make_calendar
from soxl_dash.ui import chart

ET = "America/New_York"
DAYS = ["2026-12-09", "2026-12-10", "2026-12-11"]


def synthetic_bars(extra_bars: int = 0) -> pd.DataFrame:
    """3거래일 1분봉(04:00~19:59 ET)을 만들어 5분봉으로 묶는다. extra_bars 는 마지막 날 뒤에 붙이는 5분봉 수."""
    cal = make_calendar(DAYS + ["2026-12-14"])
    rng = np.random.default_rng(7)
    idx = pd.DatetimeIndex([])
    for d in DAYS + ["2026-12-14"]:
        idx = idx.append(pd.date_range(f"{d} 04:00", f"{d} 19:59", freq="1min", tz=ET))
    close = 50 + rng.normal(0, 0.06, len(idx)).cumsum()
    open_ = close + rng.normal(0, 0.03, len(idx))
    df = pd.DataFrame({
        "open": open_, "high": np.maximum(open_, close) + rng.uniform(0, 0.05, len(idx)),
        "low": np.minimum(open_, close) - rng.uniform(0, 0.05, len(idx)), "close": close,
        "volume": rng.integers(100, 5000, len(idx)).astype(float), "trade_count": 10,
    }, index=idx)
    df["vwap"] = (df["high"] + df["low"] + df["close"]) / 3
    df["trading_date"] = assign_trading_date(df.index, cal["date"]).to_numpy()
    df["session"] = assign_sessions(df.index, cal)
    five = resample_bars(df, 5, [])
    keep = five[five["trading_date"] <= pd.Timestamp("2026-12-11")]
    extra = five[five["trading_date"] == pd.Timestamp("2026-12-14")].iloc[:extra_bars]
    return pd.concat([keep, extra])


def main() -> None:
    st.set_page_config(page_title="차트 시험", layout="wide")
    st.title("차트 컴포넌트 시험 화면 (합성 자료)")
    st.markdown(
        "**확인할 다섯 가지** (결과는 `docs/gates/chart-spike.md`에 적는다)\n"
        "1. 캔들 위에 이동평균·VWAP 선이 겹쳐 그려진다\n"
        "2. 아래에 패널 3개(거래량, RSI, MACD)가 쌓인다\n"
        "3. 점선 가격선(진입가, 손절, 익절)에 이름과 가격이 붙는다\n"
        "4. 프리마켓(노랑)과 애프터마켓(보라) 배경 음영이 보인다\n"
        "5. 차트를 확대·이동한 뒤 **아래 버튼을 눌러도** 확대 상태가 유지된다"
    )
    if "extra" not in st.session_state:
        st.session_state.extra = 0
    if st.button("새 봉 12개 추가하고 다시 실행"):
        st.session_state.extra = min(st.session_state.extra + 12, 190)
    entry = st.number_input("진입가(달러)", value=50.0, step=0.01)

    bars = synthetic_bars(st.session_state.extra)
    close = bars["close"]
    key = bars["trading_date"]
    overlays = [chart.Overlay(f"SMA {n}", ind.sma(close, n), c)
                for n, c in ((5, "#f08c00"), (20, "#2f9e44"), (60, "#7048e8"))]
    overlays.append(chart.Overlay("VWAP", ind.session_vwap(bars, key), "#e64980", 2))
    macd = ind.macd(close)
    panes = [
        chart.Pane("거래량", [chart.PaneSeries("거래량", "Histogram", bars["volume"])], 110),
        chart.Pane("RSI(14)", [chart.PaneSeries("RSI", "Line", ind.rsi(close, 14), "#7048e8")], 110),
        chart.Pane("MACD(12,26,9)", [
            chart.PaneSeries("히스토그램", "Histogram", macd["hist"], coloring="sign"),
            chart.PaneSeries("MACD", "Line", macd["macd"], "#1c7ed6"),
            chart.PaneSeries("시그널", "Line", macd["signal"], "#f08c00"),
        ], 130),
    ]
    lines = [
        chart.HLine("진입가", entry, "#495057", "solid"),
        chart.HLine("손절 -3.4%", round(entry * 0.966, 2), "#1971c2"),
        chart.HLine("익절 +6%", round(entry * 1.06, 2), "#e03131"),
    ]
    chart.render(bars, overlays, panes, lines, options=chart.ChartOptions(key="spike", zoom_level=150))
    st.caption(f"마지막 봉(KST): {bars.index[-1].tz_convert('Asia/Seoul'):%Y-%m-%d %H:%M} / ET: {bars.index[-1]:%Y-%m-%d %H:%M}")


main()
