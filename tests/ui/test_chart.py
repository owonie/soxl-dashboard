import numpy as np
import pandas as pd
import pytest

from soxl_dash.ui import chart
from soxl_dash.ui.chart import ChartOptions, HLine, Overlay, Pane, PaneSeries

ET = "America/New_York"


def bars(n=12, start="2026-12-02 09:25", sessions=None):
    idx = pd.date_range(start, periods=n, freq="1min", tz=ET)
    close = 50 + np.arange(n) * 0.1
    df = pd.DataFrame({"open": close - 0.05, "high": close + 0.2, "low": close - 0.2, "close": close,
                       "volume": np.arange(n) * 100.0 + 100}, index=idx)
    df["session"] = sessions or (["pre"] * 5 + ["regular"] * (n - 5))
    return df


def charts(b=None, **kw):
    return chart.to_component_charts(b if b is not None else bars(), **kw)


def kst_seconds(ts: str) -> int:
    return int(pd.Timestamp(ts, tz=ET).tz_convert("Asia/Seoul").tz_localize(None).tz_localize("UTC").timestamp())


def test_times_are_unix_seconds_shifted_to_kst():
    c = charts()
    first = c[0]["series"][0]["data"][0]
    assert first["time"] == kst_seconds("2026-12-02 09:25")
    # 09:25 EST = 14:25Z = 23:25 KST
    assert pd.Timestamp(first["time"], unit="s").strftime("%Y-%m-%d %H:%M") == "2026-12-02 23:25"


def test_kst_shift_follows_et_daylight_saving():
    b = bars(start="2026-07-15 09:30")
    first = charts(b)[0]["series"][0]["data"][0]["time"]
    assert pd.Timestamp(first, unit="s").strftime("%H:%M") == "22:30"  # EDT -> 22:30 KST


def test_first_series_is_candlestick_with_korean_colors():
    s = charts()[0]["series"][0]
    assert s["type"] == "Candlestick"
    assert set(s["data"][0]) == {"time", "open", "high", "low", "close"}
    up, down = ChartOptions().up_color, ChartOptions().down_color
    assert s["options"]["upColor"] == up and s["options"]["downColor"] == down
    assert s["options"]["wickUpColor"] == up and s["options"]["borderDownColor"] == down
    assert up.lower().startswith("#e") or up.lower().startswith("#f")  # 빨간 계열
    assert down.lower()[5:7] > down.lower()[1:3]  # 파란 성분이 빨간 성분보다 큼


def test_colors_configurable():
    s = charts(options=ChartOptions(up_color="#00ff00", down_color="#ff0000"))[0]["series"][0]
    assert s["options"]["upColor"] == "#00ff00" and s["options"]["downColor"] == "#ff0000"


def test_overlay_is_line_series_on_price_pane_and_drops_nan():
    ma = pd.Series([np.nan] * 3 + list(range(9)), index=bars().index, dtype=float) + 50
    c = charts(overlays=[Overlay("SMA 5", ma, "#f08c00")])
    line = c[0]["series"][1]
    assert line["type"] == "Line" and line["options"]["color"] == "#f08c00" and line["options"]["title"] == "SMA 5"
    assert len(line["data"]) == 9
    assert line["options"]["lastValueVisible"] is True and line["options"]["priceLineVisible"] is False


def test_horizontal_line_spans_all_bars_with_label_and_price():
    c = charts(lines=[HLine("진입가", 50.5, "#495057", "dashed")])
    line = c[0]["series"][1]
    assert line["type"] == "Line"
    assert [p["value"] for p in line["data"]] == [50.5, 50.5]
    times = [p["time"] for p in c[0]["series"][0]["data"]]
    assert [p["time"] for p in line["data"]] == [times[0], times[-1]]
    assert line["options"]["title"] == "진입가" and line["options"]["lineStyle"] == 2
    assert line["options"]["crosshairMarkerVisible"] is False


def test_session_shading_rectangles_for_pre_and_after_only():
    sessions = ["pre"] * 3 + ["regular"] * 4 + ["after"] * 3 + ["pre"] * 2
    b = bars(12, sessions=sessions)
    rects = charts(b)[0]["series"][0]["rectangles"]
    assert len(rects) == 3  # pre, after, pre
    times = [p["time"] for p in charts(b)[0]["series"][0]["data"]]
    assert (rects[0]["startTime"], rects[0]["endTime"]) == (times[0], times[2])
    assert (rects[1]["startTime"], rects[1]["endTime"]) == (times[7], times[9])
    assert rects[0]["fillColor"] != rects[1]["fillColor"]
    low, high = b["low"].min(), b["high"].max()
    assert rects[0]["startPrice"] < low and rects[0]["endPrice"] > high


def test_session_shading_can_be_turned_off():
    s = charts(options=ChartOptions(show_sessions=False))[0]["series"][0]
    assert not s.get("rectangles")


def test_overnight_bars_are_not_drawn_by_default():
    b = bars(8, sessions=["overnight"] * 3 + ["pre"] * 5)
    assert len(charts(b)[0]["series"][0]["data"]) == 5


def test_volume_pane_is_histogram_colored_by_candle_direction():
    b = bars()
    b.loc[b.index[1], "close"] = b.loc[b.index[1], "open"] - 0.3  # a down bar
    vol = PaneSeries("거래량", "Histogram", b["volume"], color=None)
    c = charts(b, panes=[Pane("거래량", [vol], height=120)])
    assert len(c) == 2 and c[1]["height"] == 120
    s = c[1]["series"][0]
    assert s["type"] == "Histogram"
    assert s["data"][1]["color"] == ChartOptions().down_color and s["data"][2]["color"] == ChartOptions().up_color


def test_three_panes_stack_in_order():
    b = bars()
    panes = [Pane("거래량", [PaneSeries("거래량", "Histogram", b["volume"])], 100),
             Pane("RSI", [PaneSeries("RSI", "Line", b["close"], "#7048e8")], 100),
             Pane("MACD", [PaneSeries("MACD", "Line", b["close"], "#1c7ed6"),
                           PaneSeries("히스토그램", "Histogram", b["close"] - 50)], 120)]
    c = charts(b, panes=panes)
    assert len(c) == 4
    assert [p.get("title") for p in c[1:]] == ["거래량", "RSI", "MACD"]
    assert [p["height"] for p in c] == [c[0]["height"], 100, 100, 120]


def test_timescale_shows_clock_times():
    assert charts()[0]["chart"]["timeScale"]["timeVisible"] is True


def test_attribution_logo_is_never_disabled():
    for c in charts():
        assert c.get("chart", {}).get("layout", {}).get("attributionLogo", True) is True


def test_render_passes_stable_key_and_does_not_reset_zoom_on_data_change(monkeypatch):
    seen = {}

    def fake(**kw):
        seen.update(kw)
        return 0

    monkeypatch.setattr(chart, "_component", fake)
    chart.render(bars(), options=ChartOptions(key="soxl-5m"))
    assert seen["key"] == "soxl-5m" and seen["configure_time_scale"] is True
    assert isinstance(seen["charts"], list)


def test_labels_avoid_forbidden_words():
    c = charts(lines=[HLine("전일 종가", 49.9, "#868e96")], overlays=[Overlay("VWAP", bars()["close"], "#2f9e44")])
    text = str(c)
    assert not any(w in text for w in ("매수", "매도 신호", "추천"))


def test_empty_bars_return_empty_candlestick_without_error():
    c = charts(bars().iloc[0:0])
    assert c[0]["series"][0]["data"] == []


def test_default_theme_is_dark_and_light_is_available():
    dark = charts()[0]["chart"]["layout"]
    assert dark["background"]["color"] == "#16181d" and dark["attributionLogo"] is True
    light = charts(options=ChartOptions(theme="light"))[0]["chart"]["layout"]
    assert light["background"]["color"] == "#ffffff"


def test_grid_lines_are_faint():
    grid = charts()[0]["chart"]["grid"]
    assert grid["vertLines"]["color"].startswith("rgba") and grid["horzLines"]["color"].startswith("rgba")


def test_provisional_bars_are_drawn_with_lower_opacity():
    b = bars()
    b["provisional"] = [False] * 9 + [True] * 3
    data = charts(b)[0]["series"][0]["data"]
    assert "color" not in data[0]
    last = data[-1]
    assert last["color"].startswith("rgba(") and last["borderColor"].startswith("rgba(") and last["wickColor"].startswith("rgba(")
    assert float(last["color"].rstrip(")").split(",")[-1]) < 0.7


def test_provisional_candle_color_follows_direction():
    b = bars()
    b["provisional"] = True
    b.loc[b.index[0], "close"] = b.loc[b.index[0], "open"] - 1  # 하락봉
    data = charts(b)[0]["series"][0]["data"]
    up_rgb = ChartOptions().up_color.lstrip("#")
    down_rgb = ChartOptions().down_color.lstrip("#")
    to_rgb = lambda h: ", ".join(str(int(h[i:i + 2], 16)) for i in (0, 2, 4))
    assert to_rgb(down_rgb) in data[0]["color"]
    assert to_rgb(up_rgb) in data[1]["color"]


def test_volume_pane_skips_nan_volumes_of_provisional_bars():
    b = bars()
    vol = b["volume"].copy()
    vol.iloc[-3:] = np.nan
    c = charts(b, panes=[Pane("거래량", [PaneSeries("거래량", "Histogram", vol)], 100)])
    assert len(c[1]["series"][0]["data"]) == len(b) - 3
