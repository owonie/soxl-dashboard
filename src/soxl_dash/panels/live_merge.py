"""확정 봉(저장소)과 잠정 봉(IEX, 메모리)을 시각 순으로 이어 한 계열로 만든다. 잠정 봉은 저장하지 않는다."""
from __future__ import annotations

from collections.abc import Sequence

import pandas as pd

from soxl_dash.core.sessions import ET, assign_sessions, assign_trading_date


def merge_provisional(
    confirmed: pd.DataFrame,
    provisional: pd.DataFrame | None,
    calendar: pd.DataFrame,
    sessions: Sequence[str],
) -> pd.DataFrame:
    """confirmed: store.load_bars 의 1분봉(ET 인덱스). provisional: ts(UTC) 열을 가진 IEX 1분봉.

    같은 시각의 확정 봉이 있으면 잠정 봉을 버리고, 선택한 세션 밖의 잠정 봉도 버린다.
    결과에 provisional(bool) 열을 붙인다.
    """
    base = confirmed.copy()
    base["provisional"] = False
    if provisional is None or provisional.empty:
        return base
    idx = pd.DatetimeIndex(provisional["ts"]).tz_convert(ET).rename("ts")
    prov = provisional.drop(columns=[c for c in ("ts", "feed", "fetched_at") if c in provisional.columns]).set_index(idx)
    prov["trading_date"] = assign_trading_date(idx, calendar["date"]).to_numpy()
    prov["session"] = assign_sessions(idx, calendar)
    prov = prov[prov["session"].isin(list(sessions))]
    prov = prov[~prov.index.isin(confirmed.index)]
    if len(confirmed):
        prov = prov[prov.index > confirmed.index.max()]  # 확정 구간 안의 빈 분을 잠정 봉으로 메우지 않는다
    prov = prov[~prov.index.duplicated(keep="last")]
    prov["provisional"] = True
    cols = [c for c in base.columns if c in prov.columns]
    return pd.concat([base, prov[cols]]).sort_index()
