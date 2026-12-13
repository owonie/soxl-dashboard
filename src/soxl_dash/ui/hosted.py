"""서버(Streamlit Community Cloud 등)에서 실제 자료를 쓰는 모드. 키는 환경 변수(Secrets)에서만 읽는다.

디스크가 재시작 때 초기화되므로 시작할 때 최근 1년 분봉을 임시 폴더에 받고, 이후에는 증분 갱신만 한다.
접근은 ui/access.py 의 비밀번호로 막는다. 비밀번호가 없으면 자료를 보여 주지 않는다.
"""
from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from soxl_dash.config import Credentials, Settings
from soxl_dash.data.backfill import run_backfill
from soxl_dash.data.store import Store
from soxl_dash.data.update import run_update

HISTORY_DAYS = 365


def make_source(credentials: Credentials, settings: Settings):
    from soxl_dash.data.alpaca_client import AlpacaSource

    return AlpacaSource(credentials, sip_delay_minutes=settings.alpaca.sip_delay_minutes)


def build_hosted_store(
    settings: Settings,
    credentials: Credentials,
    source=None,
    now: pd.Timestamp | None = None,
    out: Callable[[str], None] = lambda s: None,
) -> Path:
    now = now if now is not None else pd.Timestamp.now(tz="UTC")
    source = source if source is not None else make_source(credentials, settings)
    path = Path(tempfile.mkdtemp(prefix="soxl_live_"))
    start = (now - pd.Timedelta(days=HISTORY_DAYS)).strftime("%Y-%m-%d")
    run_backfill(source, Store(path), settings, start=start, now=now, out=out, sleep=_sleep)
    return path


def refresh_store(path: Path, settings: Settings, credentials: Credentials | None = None, source=None,
                  now: pd.Timestamp | None = None) -> None:
    if source is None:
        source = make_source(credentials, settings)  # type: ignore[arg-type]
    run_update(source, Store(path), settings, now=now, out=lambda s: None, sleep=_sleep)


def _sleep(seconds: float) -> None:
    import time

    time.sleep(seconds)
