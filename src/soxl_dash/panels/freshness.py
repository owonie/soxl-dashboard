"""화면 상단에 보여 줄 신선도 문구를 만든다(스펙 06 요구사항 3, 8.2)."""
from __future__ import annotations

import pandas as pd

ET = "America/New_York"
KST = "Asia/Seoul"
NO_TRADE_MINUTES = 5


def _both(ts: pd.Timestamp) -> str:
    return f"{ts.tz_convert(KST):%Y-%m-%d %H:%M} KST ({ts.tz_convert(ET):%H:%M} ET)"


def freshness_lines(
    now: pd.Timestamp,
    last_confirmed: pd.Timestamp | None,
    last_provisional: pd.Timestamp | None,
    trading: bool,
    live_feed: str,
    error: str | None,
    error_at: pd.Timestamp | None,
    notice: str | None,
) -> list[str]:
    sip = live_feed == "sip"
    out: list[str] = []
    if last_confirmed is not None:
        tag = "" if sip else " (SIP 확정, 15분 지연)"
        out.append(f"확정 구간 마지막 봉: {_both(last_confirmed)}{tag}")
    if not sip:
        if last_provisional is not None:
            out.append(f"잠정 구간 마지막 봉: {_both(last_provisional)} (IEX 잠정)")
        if trading:
            ref = last_provisional if last_provisional is not None else last_confirmed
            if ref is not None:
                gap = (now - ref).total_seconds() / 60
                if gap > NO_TRADE_MINUTES:
                    out.append(f"최근 {int(gap)}분 IEX 체결 없음, 확정 시세는 15분 지연")
    out.append(f"현재 시각: {_both(now)}")
    if error is not None and error_at is not None:
        out.append(f"마지막 갱신 실패 {error_at.tz_convert(KST):%Y-%m-%d %H:%M} KST: {error}. 이전 데이터를 그대로 보여 줍니다.")
    if notice:
        out.append(notice)
    return out
