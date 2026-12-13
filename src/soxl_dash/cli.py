"""명령줄: backfill, update, audit. build-stats 는 스펙 04에서 만든다."""
from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path

import pandas as pd

from soxl_dash.config import (
    Credentials,
    MissingCredentials,
    Settings,
    SettingsMissing,
    load_credentials,
    load_settings,
)
from soxl_dash.data.audit import render_markdown, run_audit
from soxl_dash.data.backfill import BackfillStopped, run_backfill
from soxl_dash.data.retry import RetryExhausted
from soxl_dash.data.store import Store
from soxl_dash.data.update import UpdateError, run_update


def _default_source(credentials: Credentials, settings: Settings):
    from soxl_dash.data.alpaca_client import AlpacaSource  # 키가 필요한 명령에서만 SDK 를 불러온다

    return AlpacaSource(credentials, sip_delay_minutes=settings.alpaca.sip_delay_minutes)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="soxl_dash.cli")
    sub = p.add_subparsers(dest="command", required=True)
    b = sub.add_parser("backfill", help="과거 1분봉과 일봉을 받는다")
    b.add_argument("--start", default=None, help="시작일 YYYY-MM-DD (기본: settings 의 history_start)")
    sub.add_parser("update", help="마지막 저장 시각 이후를 이어 받는다")
    sub.add_parser("audit", help="저장된 자료를 검사하고 docs/gates 에 보고서를 쓴다")
    return p


def main(
    argv: list[str] | None = None,
    *,
    settings_path: str | Path = "config/settings.toml",
    env_path: str | Path = ".env",
    gates_dir: str | Path = "docs/gates",
    source_factory: Callable[[Credentials, Settings], object] = _default_source,
    now: pd.Timestamp | None = None,
    environ: Mapping[str, str] | None = None,
    out: Callable[[str], None] = print,
    err: Callable[[str], None] = lambda s: print(s, file=sys.stderr),
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    args = _parser().parse_args(argv)
    try:
        settings = load_settings(settings_path)
    except SettingsMissing as exc:
        err(str(exc))
        return 1
    now = now if now is not None else pd.Timestamp.now(tz="UTC")
    store = Store(settings.data_dir)
    try:
        if args.command == "audit":
            return _audit(store, settings, now, Path(gates_dir), out)
        try:
            credentials = load_credentials(env_path, environ)
        except MissingCredentials as exc:
            err(str(exc))
            return 1
        source = source_factory(credentials, settings)
        if args.command == "backfill":
            run_backfill(source, store, settings, start=args.start or settings.history_start, now=now, out=out,
                         sleep=sleep)
        else:
            run_update(source, store, settings, now=now, out=out, sleep=sleep)
        return 0
    except (BackfillStopped, UpdateError) as exc:
        err(str(exc))
        return 1
    except FileNotFoundError as exc:
        err(f"저장된 자료가 없습니다. backfill 을 먼저 실행하세요. ({exc})")
        return 1
    except RetryExhausted as exc:
        err(str(exc))
        return 1
    except Exception as exc:  # noqa: BLE001 - 메시지에 키가 섞일 수 있어 종류만 알린다
        err(f"예상하지 못한 오류: {type(exc).__name__}")
        return 1


def _audit(store: Store, settings: Settings, now: pd.Timestamp, gates_dir: Path, out: Callable[[str], None]) -> int:
    report = run_audit(store, settings, now=now)
    gates_dir.mkdir(parents=True, exist_ok=True)
    path = gates_dir / f"gate1-{now:%Y-%m-%d}.md"
    path.write_text(render_markdown(report), encoding="utf-8")
    out(f"감사 기간 {report.period_start:%Y-%m-%d} ~ {report.period_end:%Y-%m-%d} ({', '.join(report.symbols)})")
    for r in report.results:
        mark = "정보" if r.kind == "info" else ("통과" if r.passed else "실패")
        out(f"[{mark}] {r.name}: {r.summary}")
    out(f"보고서: {path}")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
