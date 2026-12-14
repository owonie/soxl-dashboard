"""차트 화면. 계산은 panels/ 가 하고 이 파일은 입력을 받아 그린다.

실행: uv run streamlit run src/soxl_dash/ui/app.py
합성 자료로 보기: SOXL_DASH_DATA_DIR=data_demo (uv run python -m soxl_dash.ui.demo_data data_demo)
"""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import streamlit as st

from soxl_dash.config import Credentials, MissingCredentials, Settings, load_credentials, load_settings
from soxl_dash.core.resample import resample_bars
from soxl_dash.data.live import refresh_live
from soxl_dash.data.store import Store
from soxl_dash.panels.freshness import freshness_lines
from soxl_dash.panels.live_merge import merge_provisional
from soxl_dash.panels.market_clock import market_state
from soxl_dash.panels.bracket import plan_bracket
from soxl_dash.panels.chart_data import (
    bar_value_table,
    compute_chart_data,
    needs_adjustment,
    resolve_range,
    to_markdown,
    warmup_bars,
)
from soxl_dash.ui import access, chart, hosted, view

ET = "America/New_York"
KST = "Asia/Seoul"
ROOT = Path(__file__).resolve().parents[3]
TIMEFRAMES = {"1분": 1, "5분": 5, "15분": 15, "30분": 30, "60분": 60, "일": 0}
RANGES = {"오늘": "today", "최근 5거래일": "5d", "최근 20거래일": "20d", "날짜 선택": "date"}
SESSIONS = {"정규장만": ("regular",), "프리·애프터 포함": ("pre", "regular", "after")}
TF_FROM_SETTINGS = {"1Min": "1분", "5Min": "5분", "15Min": "15분", "30Min": "30분", "60Min": "60분", "1Day": "일"}
RANGE_FROM_SETTINGS = {"today": "오늘", "5d": "최근 5거래일", "20d": "최근 20거래일"}


@st.cache_resource(show_spinner="합성 자료를 만드는 중입니다")
def demo_store_dir() -> str:
    """합성 자료 모드: 임시 폴더에 합성 저장소를 한 번 만든다. 실제 시세가 아니다."""
    import tempfile

    from soxl_dash.ui.demo_data import build_demo_store

    path = tempfile.mkdtemp(prefix="soxl_demo_")
    build_demo_store(path)
    return path


@st.cache_resource(show_spinner="실제 자료를 받는 중입니다 (처음 한 번, 약 1분)")
def hosted_store_dir(key_id: str, secret: str) -> str:
    settings = load_app_settings()
    return str(hosted.build_hosted_store(settings, Credentials(key_id, secret)))


@st.cache_data(ttl=120, show_spinner=False)
def hosted_refresh(path: str, key_id: str, secret: str) -> str:
    """2분에 한 번만 증분 갱신한다. 같은 시간 안의 다른 방문은 캐시를 쓴다."""
    hosted.refresh_store(Path(path), load_app_settings(), Credentials(key_id, secret))
    return pd.Timestamp.now(tz="UTC").strftime("%H:%M:%S")


def _secret_env() -> dict:
    env = dict(os.environ)
    try:
        for k in ("APCA_API_KEY_ID", "APCA_API_SECRET_KEY", "APP_PASSWORD"):
            if not env.get(k) and k in st.secrets:
                env[k] = str(st.secrets[k])
    except Exception:  # noqa: BLE001 - secrets 파일이 없으면 무시한다
        pass
    return env


def _gate(env: dict) -> None:
    """실제 자료를 서버에서 보여 주기 전의 접근 확인. 통과하지 못하면 여기서 멈춘다."""
    expected = env.get("APP_PASSWORD", "")
    if not expected:
        st.error("APP_PASSWORD 가 설정되지 않아 실제 자료를 보여 주지 않습니다. Secrets 에 비밀번호를 넣으세요.")
        st.stop()
    if st.session_state.get("authed"):
        return
    entered = st.text_input("비밀번호", type="password")
    if entered:
        if access.check_password(entered, expected):
            st.session_state["authed"] = True
            st.rerun()
        else:
            import time

            time.sleep(1)  # 무차별 대입을 조금 늦춘다
            st.error("비밀번호가 맞지 않습니다.")
    st.stop()


def load_app_settings() -> Settings:
    for name in ("settings.toml", "settings.example.toml"):
        p = ROOT / "config" / name
        if p.is_file():
            return load_settings(p)
    raise FileNotFoundError("config/settings.toml 이 없습니다")


@st.cache_data(show_spinner=False)
def cached_load(data_dir: str, symbol: str, start: str, end: str, sessions: tuple, minutes: int, warmup: int,
                last_ts: str):
    """키에 마지막 저장 시각을 넣어, 자료가 갱신되면 캐시가 바뀐다."""
    store = Store(data_dir)
    daily = store.load_daily(symbol, "1900-01-01", "2200-01-01")
    span = daily[(daily.index >= pd.Timestamp(start) - pd.Timedelta(days=30)) & (daily.index <= pd.Timestamp(end))]
    adjusted = needs_adjustment(span)
    if minutes == 0:
        d = store.load_daily(symbol, "1900-01-01", end, adjusted=adjusted)
        bars = d[["open", "high", "low", "close", "volume"]].copy()
        bars["vwap"] = float("nan")
        bars["trade_count"] = 0
        bars["trading_date"] = bars.index
        bars["session"] = "regular"
        bars.index = bars.index.tz_localize(ET)
        vstart = pd.Timestamp(start).tz_localize(ET)
        return bars[bars.index >= vstart - pd.Timedelta(days=int(warmup * 1.6) + 7)], vstart, adjusted, daily
    bars, vstart = store.load_bars_with_warmup(symbol, start, end, sessions, adjusted, minutes, warmup)
    return bars, vstart, adjusted, daily


REFRESH_CHOICES = (5, 10, 30, 60)


@st.cache_resource
def live_state() -> dict:
    """프로세스 안의 모든 화면 세션이 공유하는 잠정 봉과 갱신 상태. 파일에 쓰지 않는다."""
    return {"prov": {}, "error": None, "error_at": None, "notice": None, "last_run": None,
            "backoff_until": None, "confirmed_end": None}


def _now() -> pd.Timestamp:
    forced = os.environ.get("SOXL_DASH_NOW")  # 시험용: 현재 시각 고정
    return pd.Timestamp(forced, tz="UTC") if forced else pd.Timestamp.now(tz="UTC")


def run_live_refresh(source, store: Store, settings: Settings, now: pd.Timestamp, interval: int, live_feed: str) -> None:
    """공유 상태를 갱신한다. 같은 주기 안에 다른 세션이 이미 갱신했으면 건너뛴다. 429 이면 주기를 두 배로 늘린다."""
    state = live_state()
    if state["backoff_until"] is not None and now < state["backoff_until"]:
        return
    if state["last_run"] is not None and (now - state["last_run"]).total_seconds() < interval * 0.9:
        return
    res = refresh_live(source, store, settings, now, live_feed)
    state["last_run"] = now
    state["notice"] = res.notice
    if res.error is None:
        state["error"], state["error_at"], state["prov"] = None, None, res.provisional
    else:
        state["error"], state["error_at"] = res.error, res.error_at  # 이전 잠정 봉은 그대로 둔다
        if res.rate_limited:
            state["backoff_until"] = now + pd.Timedelta(seconds=2 * interval)
    if res.confirmed_end is not None:
        state["confirmed_end"] = res.confirmed_end


def with_provisional(store: Store, calendar: pd.DataFrame, symbol: str, bars: pd.DataFrame, opts: dict,
                     prov: pd.DataFrame | None, adjusted: bool) -> pd.DataFrame:
    """마지막 거래일의 1분 확정 봉에 잠정 봉을 이어 붙이고 N분봉으로 다시 묶어 bars 의 그 날을 바꾼다."""
    if prov is None or prov.empty or opts["minutes"] == 0 or adjusted:
        return bars
    day = pd.DatetimeIndex(prov["ts"]).tz_convert(ET).tz_localize(None).normalize().max()
    one = store.load_bars(symbol, day, day, opts["sessions"], False, 1)
    merged = merge_provisional(one, prov, calendar, opts["sessions"])
    if not merged["provisional"].any():
        return bars
    early = calendar.loc[calendar["is_early_close"], "date"]
    tail = resample_bars(merged, opts["minutes"], early)
    base = bars[bars["trading_date"] != day].copy()
    base["provisional"] = False
    return pd.concat([base, tail]).sort_index()


def draw_symbol(settings: Settings, store: Store, symbol: str, opts: dict, plan, key_suffix: str, calendar=None,
                prov: pd.DataFrame | None = None):
    cfg = opts["cfg"]
    last = store.last_ts(symbol)
    bars, vstart, adjusted, daily = cached_load(
        str(store.root), symbol, str(opts["start"].date()), str(opts["end"].date()), opts["sessions"],
        opts["minutes"], warmup_bars(cfg), str(last))
    if bars[bars.index >= vstart].empty:
        st.info(f"{symbol}: 선택한 구간에 봉이 없습니다.")
        return None
    if calendar is not None:
        bars = with_provisional(store, calendar, symbol, bars, opts, prov, adjusted)
    data = compute_chart_data(bars, vstart, cfg, daily=daily, intraday=opts["minutes"] > 0)
    overlays, panes, lines = view.build_inputs(data, plan if plan is not None else None, cfg.volume_on)
    chart.render(data.bars, overlays, panes, lines,
                 options=chart.ChartOptions(up_color=cfg.up_color, down_color=cfg.down_color,
                                            key=f"{symbol}-{opts['tf']}-{opts['range']}-{key_suffix}"))
    note = "조정 가격(역분할일을 넘는 구간)" if adjusted else "원시 가격"
    st.caption(f"{symbol} · {note}")
    return data


def main() -> None:
    settings = load_app_settings()
    cfg0 = settings.chart
    demo = os.environ.get("SOXL_DASH_DEMO") == "1" or st.session_state.get("demo", False)
    is_hosted = os.environ.get("SOXL_DASH_HOSTED") == "1" and not demo
    if is_hosted:
        st.set_page_config(page_title="SOXL·SOXS 차트", layout="wide")
        env = _secret_env()
        _gate(env)
        try:
            cred = load_credentials(env_path=None, environ=env)  # 서버 모드는 .env 파일을 읽지 않는다
        except MissingCredentials as exc:
            st.error(str(exc))
            st.stop()
        try:
            data_dir = Path(hosted_store_dir(cred.key_id, cred.secret_key))
            hosted_refresh(str(data_dir), cred.key_id, cred.secret_key)
        except Exception as exc:  # noqa: BLE001 - 메시지에 키가 섞일 수 있어 종류만 알린다
            st.error(f"실제 자료를 받지 못했습니다: {type(exc).__name__}. 잠시 뒤 다시 시도하세요.")
            st.stop()
    elif demo:
        data_dir = Path(demo_store_dir())
    else:
        data_dir = Path(os.environ.get("SOXL_DASH_DATA_DIR", settings.data_dir))
        if not data_dir.is_absolute():
            data_dir = ROOT / data_dir
    if not is_hosted:
        st.set_page_config(page_title="SOXL·SOXS 차트", layout="wide")
    if demo:
        st.warning("합성 자료로 만든 데모 화면입니다. 실제 시세가 아닙니다.")
    store = Store(data_dir)
    try:
        calendar = store.load_calendar()
    except FileNotFoundError:
        st.title("SOXL·SOXS 차트")
        st.warning("저장된 자료가 없습니다. `backfill` 을 먼저 실행하세요.")
        st.write("키 없이 화면만 둘러보려면 합성 자료(실제 시세가 아님)로 볼 수 있습니다.")
        if st.button("합성 자료로 둘러보기"):
            st.session_state["demo"] = True
            st.rerun()
        st.stop()

    sb = st.sidebar
    sb.header("보기")
    symbol = sb.radio("종목", list(settings.symbols), index=list(settings.symbols).index(cfg0.default_symbol), horizontal=True)
    both = sb.checkbox("두 종목 나란히", value=False)
    tf_names = list(TIMEFRAMES)
    tf = sb.selectbox("봉 주기", tf_names, index=tf_names.index(TF_FROM_SETTINGS.get(cfg0.default_timeframe, "5분")))
    rng_names = list(RANGES)
    rng = sb.selectbox("기간", rng_names, index=rng_names.index(RANGE_FROM_SETTINGS.get(cfg0.default_range, "최근 5거래일")))
    trading = pd.DatetimeIndex(calendar["date"])
    last_day = store.last_ts(symbol)
    have = trading[trading <= (last_day.tz_convert(ET).tz_localize(None).normalize() if last_day is not None else trading[-1])]
    picked = sb.date_input("날짜", value=have[-1].date(), min_value=have[0].date(), max_value=have[-1].date()) if rng == "날짜 선택" else None
    sess_names = list(SESSIONS)
    sess = sb.radio("세션 범위", sess_names, index=1 if cfg0.include_extended else 0)

    sb.header("지표")
    sma_on = sb.multiselect("이동평균(단순)", [5, 10, 20, 60, 120, 200], default=list(cfg0.sma))
    vwap_on = sb.checkbox("VWAP", value=cfg0.vwap_on)
    anchor = "regular"
    if vwap_on and sess == "프리·애프터 포함":
        anchor = "pre" if sb.radio("VWAP 기준점", ["정규장 09:30", "프리마켓 04:00"]) == "프리마켓 04:00" else "regular"
    boll = sb.checkbox("볼린저 밴드", value=cfg0.bollinger_on)
    vol = sb.checkbox("거래량", value=cfg0.volume_on)
    rsi = sb.checkbox(f"RSI({cfg0.rsi_n})", value=cfg0.rsi_on)
    macd = sb.checkbox(f"MACD({cfg0.macd_fast},{cfg0.macd_slow},{cfg0.macd_signal})", value=cfg0.macd_on)
    sb.header("기준선")
    prev_close = sb.checkbox("전일 종가", value=cfg0.prev_close)
    day_hl = sb.checkbox("당일 고가·저가", value=cfg0.day_high_low)
    pre_hl = sb.checkbox("프리마켓 고가·저가", value=cfg0.premarket_high_low)

    from dataclasses import replace
    cfg = replace(cfg0, sma=tuple(sma_on), vwap_on=vwap_on, vwap_anchor=anchor, bollinger_on=boll, volume_on=vol,
                  rsi_on=rsi, macd_on=macd, prev_close=prev_close, day_high_low=day_hl, premarket_high_low=pre_hl)
    start, end = resolve_range(have, RANGES[rng], pd.Timestamp(picked) if picked else None)
    opts = dict(cfg=cfg, start=start, end=end, sessions=SESSIONS[sess], minutes=TIMEFRAMES[tf], tf=tf, range=rng)

    st.title("SOXL·SOXS 차트")

    with st.expander("진입가로 익절·손절 가격 보기", expanded=False):
        c1, c2, c3, c4 = st.columns(4)
        order_krw = c1.number_input("주문 금액(원)", value=settings.order.amount_krw, step=100_000)
        usd_krw = c2.number_input("환율(가정, 원/달러)", value=float(settings.order.usd_krw), step=10.0)
        if "entry" not in st.session_state:
            st.session_state.entry = 0.0
        if c4.button("현재가로", help="마지막 확정 봉의 종가를 넣습니다"):
            recent = store.load_bars(symbol, have[-1], have[-1], sessions=("pre", "regular", "after"))
            if len(recent):
                st.session_state.entry = round(float(recent["close"].iloc[-1]), 2)
        entry = c3.number_input("진입가(달러)", min_value=0.0, step=0.01, key="entry", format="%.2f")
        plan = None
        if entry > 0:
            plan = plan_bracket(entry, order_krw, usd_krw, settings.order.stop_loss, settings.order.take_profits)
            st.write(f"예산 {plan.budget_usd:,.2f}달러 → **{plan.shares}주** ({plan.amount_usd:,.2f}달러, 남는 돈 {plan.leftover_usd:,.2f}달러). 환율은 가정입니다.")
            st.write(f"손절가 {plan.stop_price:,.2f}달러 (-{plan.stop * 100:.1f}%)")
            if plan.shares:
                st.dataframe(pd.DataFrame([{
                    "익절 폭": f"+{t.pct * 100:g}%", "익절가(달러)": t.price, "왕복 비용(달러)": round(t.cost_usd, 2),
                    "왕복 비용(bp)": round(t.cost_bp, 1), "손익분기 승률": f"{t.breakeven_win_rate * 100:.1f}%"}
                    for t in plan.take_profits]), hide_index=True)
                st.caption("비용은 수수료 0.1%, 스프레드 1틱(가정), 매도 수수료를 반영한 값입니다. 주문은 증권사 앱에서 직접 냅니다.")
            else:
                st.warning("이 예산으로는 1주도 살 수 없습니다.")

    now = _now()
    market = market_state(now, calendar)
    live_cred = None
    if not demo:
        if is_hosted:
            live_cred = cred
        else:
            try:
                live_cred = load_credentials(env_path=ROOT / ".env", environ=os.environ)
            except MissingCredentials:
                live_cred = None
    live_feed = os.environ.get("ALPACA_LIVE_FEED", "iex")
    sb.header("자동 갱신")
    if live_cred is None:
        sb.caption("키가 있을 때만 자동 갱신이 켜집니다(합성 자료 모드에서는 꺼짐).")
        auto, interval = False, 10
    else:
        auto = sb.checkbox("자동 갱신", value=True)
        interval = sb.selectbox("주기(초)", list(REFRESH_CHOICES), index=1)
    live_active = bool(live_cred) and auto and market.state == "trading"
    source = hosted.make_source(live_cred, settings) if live_active else None

    def live_area() -> None:
        state = live_state()
        if live_active and source is not None:
            run_live_refresh(source, store, settings, _now(), interval, live_feed)
        t_now = _now()
        symbols = list(settings.symbols) if both else [symbol]
        cols = st.columns(len(symbols))
        datas = {}
        for col, sym in zip(cols, symbols):
            with col:
                datas[sym] = draw_symbol(settings, store, sym, opts, plan if sym == symbol else None,
                                         "x2" if both else "x1", calendar=calendar_df, prov=state["prov"].get(sym))
        cur = datas.get(symbol)
        last_conf = store.last_ts(symbol)
        prov_df = state["prov"].get(symbol)
        last_prov = pd.Timestamp(prov_df["ts"].max()) if prov_df is not None and not prov_df.empty else None
        lines_ = freshness_lines(t_now, last_conf, last_prov, market.state == "trading", live_feed,
                                 state["error"], state["error_at"], state["notice"])
        if live_cred is None or not auto:
            lines_.insert(0, "자동 갱신 꺼짐. 저장소의 확정 봉만 보여 줍니다." if live_cred else "출처: 저장소(SIP 확정)")
        if market.state != "trading":
            lines_.insert(0, market.label)
        st.caption("  \n".join(lines_))

        st.subheader("값 조회")
        if cur is not None and len(cur.bars):
            lastbar = cur.bars.index[-1].tz_convert(KST)
            d = st.date_input("날짜(KST)", value=lastbar.date(), key="lookup_date")
            t = st.time_input("시각(KST)", value=lastbar.time(), key="lookup_time")
            at = pd.Timestamp.combine(d, t).tz_localize(KST).tz_convert(ET)
            try:
                table = bar_value_table(cur, at)
                st.caption(f"{symbol} {tf}봉 · {table.attrs['kst']} KST ({table.attrs['et']} ET)")
                st.dataframe(table, hide_index=True)
                st.code(to_markdown(table, symbol, tf), language="markdown")
            except ValueError:
                st.info("그 시각 이전에 보이는 봉이 없습니다. 기간을 넓혀 보세요.")

    calendar_df = calendar
    st.fragment(run_every=interval if live_active else None)(live_area)()


main()
