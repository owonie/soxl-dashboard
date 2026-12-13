"""데이터 감사(관문 1). 저장된 자료만 읽고 네트워크와 키를 쓰지 않는다.

판정 항목(judge)만 통과 여부를 정하고, 정보 항목(info)은 값만 보고한다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from soxl_dash.config import Settings
from soxl_dash.core.sessions import ET, assign_sessions
from soxl_dash.data.store import Store

REGULAR_OPEN_MIN = 570
CORR_LIMIT = -0.98
OUTLIER_RETURN = 0.10
SEALED_NOTE = "봉인 구간(2026-01~2026-12) 포함"


@dataclass
class CheckResult:
    name: str
    kind: str  # "judge" | "info"
    passed: bool | None
    summary: str
    detail: pd.DataFrame | None = None


@dataclass
class AuditReport:
    results: list[CheckResult]
    period_start: pd.Timestamp
    period_end: pd.Timestamp
    generated_at: pd.Timestamp
    symbols: tuple[str, ...]
    failed: list[CheckResult] = field(init=False)

    def __post_init__(self) -> None:
        self.failed = [r for r in self.results if r.kind == "judge" and not r.passed]

    @property
    def ok(self) -> bool:
        return not self.failed


# ---------------------------------------------------------------------------
# 준비
# ---------------------------------------------------------------------------

def _annotate(df: pd.DataFrame, cal: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    et = pd.DatetimeIndex(out["ts"]).tz_convert(ET)
    out["date"] = et.tz_localize(None).normalize()
    out["minute"] = et.hour * 60 + et.minute
    early = set(pd.DatetimeIndex(cal.loc[cal["is_early_close"], "date"]))
    close_min = np.where(out["date"].isin(early), 780, 960)
    out["regular"] = out["date"].isin(set(cal["date"])) & (out["minute"] >= REGULAR_OPEN_MIN) & (out["minute"] < close_min)
    return out


def _fmt(d) -> str:
    return f"{pd.Timestamp(d):%Y-%m-%d}"


def _dst_sundays(first: pd.Timestamp, last: pd.Timestamp) -> list[pd.Timestamp]:
    out = []
    for year in range(first.year, last.year + 1):
        march = pd.date_range(f"{year}-03-01", f"{year}-03-31", freq="W-SUN")[1]  # 둘째 일요일
        nov = pd.date_range(f"{year}-11-01", f"{year}-11-30", freq="W-SUN")[0]  # 첫째 일요일
        out += [d for d in (march, nov) if first - pd.Timedelta(days=7) <= d <= last + pd.Timedelta(days=7)]
    return out


# ---------------------------------------------------------------------------
# 검사
# ---------------------------------------------------------------------------

def _check_missing_days(frames, days_by_symbol) -> CheckResult:
    rows = []
    for sym, f in frames.items():
        have = set(f.loc[f["regular"], "date"])
        rows += [(sym, _fmt(d)) for d in days_by_symbol[sym] if d not in have]
    detail = pd.DataFrame(rows, columns=["symbol", "date"])
    return CheckResult("거래일 누락", "judge", detail.empty, f"누락 {len(detail)}일", detail)


def _check_duplicates(raws) -> CheckResult:
    parts, total = [], 0
    for sym, raw in raws.items():
        dup = raw.duplicated("ts", keep=False)
        total += int(raw.duplicated("ts").sum())
        parts.append(raw[dup].head(50).assign(symbol=sym))
    detail = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
    return CheckResult("중복", "judge", total == 0, f"중복 {total}건", detail)


def _check_integrity(frames) -> CheckResult:
    parts, total = [], 0
    for sym, f in frames.items():
        o, h, l, c, v = f["open"], f["high"], f["low"], f["close"], f["volume"]
        bad = (
            (l > np.minimum(o, c)) | (np.maximum(o, c) > h) | (v < 0)
            | f[["open", "high", "low", "close", "volume"]].isna().any(axis=1)
        )
        total += int(bad.sum())
        parts.append(f.loc[bad, ["ts", "open", "high", "low", "close", "volume"]].head(50).assign(symbol=sym))
    detail = pd.concat(parts, ignore_index=True)
    return CheckResult("가격 정합성", "judge", total == 0, f"위반 {total}건", detail)


def _check_vwap(frames) -> CheckResult:
    total = 0
    parts = []
    for sym, f in frames.items():
        bad = (f["vwap"] < f["low"] - 1e-9) | (f["vwap"] > f["high"] + 1e-9)
        total += int(bad.sum())
        parts.append(f.loc[bad, ["ts", "low", "high", "vwap"]].head(50).assign(symbol=sym))
    return CheckResult("vwap 범위", "info", None, f"저가·고가 밖의 vwap {total}건", pd.concat(parts, ignore_index=True))


def _check_missing_rate(frames, cal) -> CheckResult:
    early = set(pd.DatetimeIndex(cal.loc[cal["is_early_close"], "date"]))
    rows = []
    for sym, f in frames.items():
        reg = f[f["regular"]].groupby("date").size()
        expected = pd.Series([210 if d in early else 390 for d in reg.index], index=reg.index)
        rate = (expected - reg) / expected
        for year, g in rate.groupby(rate.index.year):
            rows.append({"symbol": sym, "year": int(year), "days": len(g), "mean": g.mean(), "median": g.median(),
                         "p95": g.quantile(0.95), "max": g.max()})
    detail = pd.DataFrame(rows)
    mean = detail["mean"].mean() if len(detail) else float("nan")
    return CheckResult("정규장 결측률", "info", None, f"평균 결측률 {mean * 100:.2f}% (연도별 분포는 표)", detail)


def _check_minute_vs_daily(store, frames) -> CheckResult:
    rows = []
    for sym, f in frames.items():
        reg = f[f["regular"]]
        g = reg.groupby("date").agg(hi=("high", "max"), lo=("low", "min"), vol=("volume", "sum"))
        try:
            d = store.load_daily(sym, "1900-01-01", "2200-01-01")
        except FileNotFoundError:
            continue
        j = g.join(d[["high", "low", "volume"]], how="inner")
        if j.empty:
            continue
        rows.append({
            "symbol": sym, "days": len(j),
            "high_match_pct": float(((j["hi"] - j["high"]).abs() <= 0.005).mean() * 100),
            "low_match_pct": float(((j["lo"] - j["low"]).abs() <= 0.005).mean() * 100),
            "volume_ratio_p05": float((j["vol"] / j["volume"]).quantile(0.05)),
            "volume_ratio_median": float((j["vol"] / j["volume"]).median()),
            "volume_ratio_p95": float((j["vol"] / j["volume"]).quantile(0.95)),
        })
    detail = pd.DataFrame(rows)
    text = "; ".join(f"{r.symbol} 고가 {r.high_match_pct:.1f}% 저가 {r.low_match_pct:.1f}% 일치({r.days}일)"
                     for r in detail.itertuples()) or "대조할 일봉이 없습니다"
    return CheckResult("분봉과 일봉 대조", "info", None, text, detail)


def _daily_adj(store, sym):
    d = store.load_daily(sym, "1900-01-01", "2200-01-01")
    d = d.assign(adj_return=d["adj_close"].pct_change())
    return d


def _check_reverse_split(store, settings, cal) -> CheckResult:
    name = "역분할 전후"
    actions = store.load_corporate_actions()
    rs = actions[(actions["type"] == "reverse_split") & actions["symbol"].isin(settings.symbols)]
    expected = {(e.symbol, e.date, float(e.ratio)) for e in settings.audit.expected_reverse_splits}
    found = {(r.symbol, _fmt(r.ex_date), float(max(r.old_rate, r.new_rate) / min(r.old_rate, r.new_rate)))
             for r in rs.itertuples()}
    notes = [f"기대 사건이 표에 없음: {s} {d} 비율 {r:g}" for s, d, r in sorted(expected - found)]
    notes += [f"표에만 있는 사건: {s} {d} 비율 {r:g}" for s, d, r in sorted(found - expected)]
    if rs.empty:
        return CheckResult(name, "judge", False, "기업 행위 표에 reverse_split 이 없어 검사할 수 없습니다. " + " ".join(notes))
    cfg = settings.audit
    trading = pd.DatetimeIndex(cal["date"])
    daily = {s: _daily_adj(store, s) for s in settings.symbols}
    ok_all, lines, detail_parts = True, [], []
    for r in rs.itertuples():
        sym, ratio = r.symbol, float(max(r.old_rate, r.new_rate) / min(r.old_rate, r.new_rate))
        later = trading[trading >= pd.Timestamp(r.ex_date)]
        d = daily[sym]
        if len(later) == 0 or later[0] not in d.index or d.index.get_loc(later[0]) < 1:
            ok_all = False
            lines.append(f"{sym} {_fmt(r.ex_date)}: 일봉에서 사건일 전후를 찾지 못했습니다")
            continue
        event = later[0]
        pos = d.index.get_loc(event)
        factor_ratio = d["adj_factor"].iloc[pos - 1] / d["adj_factor"].iloc[pos]
        ok1 = bool(abs(factor_ratio / ratio - 1) <= cfg.split_factor_tol)
        partner = [s for s in settings.symbols if s != sym]
        if partner and event in daily[partner[0]].index:
            ret_sum = d["adj_return"].iloc[pos] + daily[partner[0]].loc[event, "adj_return"]
            ok2 = bool(abs(ret_sum) <= cfg.split_return_sum_tol)
            sum_text = f"{partner[0]}와 조정 수익률 합 {ret_sum * 100:.2f}%p"
        else:
            ok2, sum_text = False, "상대 종목의 조정 수익률을 찾지 못함(합 계산 불가)"
        raw_ratio = d["close"].iloc[pos - 1] / d["close"].iloc[pos]
        aux_raw = abs(raw_ratio / ratio - 1) <= cfg.split_tol
        aux_ret = abs(d["adj_return"].iloc[pos]) <= cfg.max_abs_adj_return
        ok_all &= ok1 and ok2
        lines.append(
            f"{sym} {_fmt(event)} 비율 {ratio:g}: 조정 계수 비 {factor_ratio:.4f}({'통과' if ok1 else '실패'}), "
            f"{sum_text}({'통과' if ok2 else '실패'}); 보조: 원시 종가 비율 {raw_ratio:.2f}"
            f"({'범위 안' if aux_raw else '범위 밖'}), 조정 수익률 {d['adj_return'].iloc[pos] * 100:.2f}%"
            f"({'범위 안' if aux_ret else '범위 밖'})"
        )
        for s in settings.symbols:
            ds = daily[s]
            if event not in ds.index:
                continue
            p = ds.index.get_loc(event)
            w = ds.iloc[max(p - 5, 0): p + 6]
            detail_parts.append(pd.DataFrame({
                "symbol": s, "date": [_fmt(x) for x in w.index], "raw_close": w["close"].to_numpy(),
                "adj_factor": w["adj_factor"].to_numpy(), "adj_return": w["adj_return"].to_numpy(),
                "event": f"{sym} {_fmt(event)}",
            }))
    detail = pd.concat(detail_parts, ignore_index=True) if detail_parts else None
    return CheckResult(name, "judge", ok_all, " | ".join(lines + notes), detail)


def _check_dst(frames, days_by_symbol, first, last) -> CheckResult:
    sundays = _dst_sundays(first, last)
    missing = []
    checked = 0
    for sym, f in frames.items():
        have = set(f.loc[f["minute"] == REGULAR_OPEN_MIN, "date"])
        for sun in sundays:
            for d in days_by_symbol[sym]:
                if sun - pd.Timedelta(days=7) <= d <= sun + pd.Timedelta(days=7):
                    checked += 1
                    if d not in have:
                        missing.append((sym, _fmt(d), _fmt(sun)))
    detail = pd.DataFrame(missing, columns=["symbol", "date", "dst_sunday"])
    return CheckResult("서머타임 주", "judge", detail.empty,
                       f"전환일 {len(sundays)}개 전후 {checked}개 거래일 확인, 09:30 ET 봉 없음 {len(detail)}건", detail)


def _check_early_close(frames, cal) -> CheckResult:
    rows = []
    early = pd.DatetimeIndex(cal.loc[cal["is_early_close"], "date"])
    for sym, f in frames.items():
        for d in early:
            day = f[(f["date"] == d) & (f["minute"] >= 780)]
            if f[f["date"] == d].empty:
                continue
            labels = assign_sessions(pd.DatetimeIndex(day["ts"]).tz_convert(ET), cal) if len(day) else []
            rows.append({"symbol": sym, "date": _fmt(d), "bars_after_13h": len(day),
                         "regular_after_13h": int(sum(1 for x in labels if x == "regular"))})
    detail = pd.DataFrame(rows, columns=["symbol", "date", "bars_after_13h", "regular_after_13h"])
    bad = int((detail["regular_after_13h"] > 0).sum()) if len(detail) else 0
    return CheckResult("조기 폐장", "judge", bad == 0, f"조기 폐장일 {len(detail)}건 확인, 13:00 이후 정규장 봉이 있는 날 {bad}건", detail)


def _check_correlation(store, settings) -> CheckResult:
    a, b = settings.symbols[:2]
    da, db = _daily_adj(store, a), _daily_adj(store, b)
    j = pd.DataFrame({f"ret_{a}": da["adj_return"], f"ret_{b}": db["adj_return"],
                      f"adj_factor_{a}": da["adj_factor"], f"adj_factor_{b}": db["adj_factor"]}).dropna(
        subset=[f"ret_{a}", f"ret_{b}"])
    corr = float(j[f"ret_{a}"].corr(j[f"ret_{b}"]))
    passed = bool(corr <= CORR_LIMIT)
    detail = None
    if not passed:
        order = (j[f"ret_{a}"] + j[f"ret_{b}"]).abs().sort_values(ascending=False).index[:10]
        detail = j.loc[order].rename_axis("date").reset_index()
        detail["date"] = [_fmt(x) for x in detail["date"]]
    return CheckResult("일간 수익률 상관", "judge", passed,
                       f"조정 일간 수익률 상관 {corr:.4f} (기준 ≤ {CORR_LIMIT}, {len(j)}일)", detail)


def _regular_returns(frames, sym) -> pd.Series:
    f = frames[sym]
    f = f[f["regular"]].set_index("ts")
    return f["close"].groupby(f["date"]).pct_change()


def _check_minute_sign(frames, settings) -> CheckResult:
    a, b = settings.symbols[:2]
    ra, rb = _regular_returns(frames, a), _regular_returns(frames, b)
    j = pd.concat([ra, rb], axis=1, keys=["a", "b"], join="inner", sort=False).dropna()
    j = j[(j["a"] != 0) & (j["b"] != 0)]
    share = float((np.sign(j["a"]) != np.sign(j["b"])).mean() * 100) if len(j) else float("nan")
    return CheckResult("분 단위 일관성", "info", None, f"두 종목 1분 수익률 부호가 반대인 비율 {share:.1f}% ({len(j)}개 분)")


def _check_outliers(frames) -> CheckResult:
    parts = []
    for sym in frames:
        f = frames[sym]
        f = f[f["regular"]]
        r = f["close"].groupby(f["date"]).pct_change()
        bad = r.abs() > OUTLIER_RETURN
        parts.append(pd.DataFrame({"symbol": sym, "ts": f.loc[bad, "ts"], "close": f.loc[bad, "close"],
                                   "ret": r[bad]}))
    detail = pd.concat(parts, ignore_index=True)
    detail = detail.reindex(detail["ret"].abs().sort_values(ascending=False).index).head(100).reset_index(drop=True)
    return CheckResult("이상값", "info", None, f"1분 수익률 절대값 > 10%인 봉 {len(detail)}개(상위 100개까지 표시)", detail)


# ---------------------------------------------------------------------------
# 실행과 보고서
# ---------------------------------------------------------------------------

def run_audit(store: Store, settings: Settings, now: pd.Timestamp | None = None) -> AuditReport:
    now = now if now is not None else pd.Timestamp.now(tz="UTC")
    cal = store.load_calendar()
    delay = pd.Timedelta(minutes=settings.alpaca.sip_delay_minutes)
    complete = pd.DatetimeIndex(cal.loc[cal["close_utc"] + delay <= now, "date"])
    raws = {s: store.load_all_bars_raw(s) for s in settings.symbols}
    frames = {}
    for s, raw in raws.items():
        dedup = raw.drop_duplicates("ts", keep="last").sort_values("ts").reset_index(drop=True)
        frames[s] = _annotate(dedup, cal)
    days_by_symbol, firsts = {}, []
    for s, f in frames.items():
        first = f["date"].min() if len(f) else complete.max()
        firsts.append(first)
        days_by_symbol[s] = complete[complete >= first]
    period_start, period_end = min(firsts), complete.max()
    results = [
        _check_missing_days(frames, days_by_symbol),
        _check_duplicates(raws),
        _check_integrity(frames),
        _check_vwap(frames),
        _check_missing_rate(frames, cal),
        _check_minute_vs_daily(store, frames),
        _check_reverse_split(store, settings, cal),
        _check_dst(frames, days_by_symbol, period_start, period_end),
        _check_early_close(frames, cal),
        _check_correlation(store, settings),
        _check_minute_sign(frames, settings),
        _check_outliers(frames),
    ]
    return AuditReport(results, period_start, period_end, now, tuple(settings.symbols))


def _table(df: pd.DataFrame, limit: int = 60) -> str:
    if df is None or df.empty:
        return "(없음)"
    shown = df.head(limit)
    cols = list(shown.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for _, row in shown.iterrows():
        cells = [f"{v:.6g}" if isinstance(v, float) else str(v) for v in row]
        lines.append("| " + " | ".join(cells) + " |")
    if len(df) > limit:
        lines.append(f"\n(상위 {limit}행만 표시, 전체 {len(df)}행)")
    return "\n".join(lines)


def render_markdown(report: AuditReport) -> str:
    verdict = "통과" if report.ok else "실패"
    out = [
        f"# 관문 1 데이터 감사 ({report.generated_at:%Y-%m-%d})",
        "",
        f"- 생성 시각: {report.generated_at:%Y-%m-%d %H:%M} UTC",
        f"- 검사 기간: {_fmt(report.period_start)} ~ {_fmt(report.period_end)} (종목: {', '.join(report.symbols)})",
        f"- 범위: {SEALED_NOTE}. 감사는 가격의 정합성만 보고 성과를 계산하지 않는다.",
        f"- 판정 결과: **{verdict}**",
        "",
        "## 요약",
        "",
        "| 항목 | 구분 | 결과 | 요약 |",
        "|---|---|---|---|",
    ]
    for r in report.results:
        kind = "판정" if r.kind == "judge" else "정보"
        result = "정보" if r.kind == "info" else ("통과" if r.passed else "실패")
        out.append(f"| {r.name} | {kind} | {result} | {r.summary.replace('|', '/')} |")
    out += ["", "## 상세", ""]
    for r in report.results:
        out += [f"### {r.name}", "", r.summary, "", _table(r.detail), ""]
    out += [
        "## 수동 대조 (직접 기입)",
        "",
        "- [ ] 임의의 5거래일을 골라 증권사 차트의 일봉 시가·고가·저가·종가와 눈으로 대조했다",
        "",
        "| 날짜 | 종목 | 증권사 시가/고가/저가/종가 | 저장소 시가/고가/저가/종가 | 차이와 원인 |",
        "|---|---|---|---|---|",
        "| | | | | |",
        "",
        "참고: Alpaca 일봉의 시가·종가가 개장·마감 경매 가격인지, 거래량에 프리·애프터가 들어가는지는 위 \"분봉과 일봉 대조\"의 결과로 기록한다.",
        "",
    ]
    return "\n".join(out)
