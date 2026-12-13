"""설정과 키 읽기. 키 값은 어디에도 출력하지 않는다."""
from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

KEY_ID_VAR = "APCA_API_KEY_ID"
SECRET_VAR = "APCA_API_SECRET_KEY"


class SettingsMissing(Exception):
    """config/settings.toml 이 없다."""


class MissingCredentials(Exception):
    """키가 없거나 비어 있다. 메시지에는 변수 이름만 담는다."""

    def __init__(self, names: list[str]) -> None:
        self.names = tuple(names)
        super().__init__("필요한 환경 변수가 비어 있습니다: " + ", ".join(names))


# ---------------------------------------------------------------------------
# .env 파서
# ---------------------------------------------------------------------------

def _strip_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def parse_env(text: str) -> dict[str, str]:
    """KEY=VALUE 한 줄씩. #으로 시작하는 줄과 빈 줄은 무시하고, 값 양끝의 따옴표 한 쌍만 제거한다.

    변수 치환은 하지 않는다. '=' 가 없는 줄은 무시한다.
    """
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if not key:
            continue
        out[key] = _strip_quotes(value.strip())
    return out


@dataclass(frozen=True)
class Credentials:
    key_id: str
    secret_key: str

    def __repr__(self) -> str:  # 값이 새지 않게 한다
        return "Credentials(***)"

    __str__ = __repr__


def load_credentials(
    env_path: str | Path = ".env",
    environ: Mapping[str, str] | None = None,
) -> Credentials:
    """이미 설정된(비어 있지 않은) 환경 변수가 .env 보다 우선한다."""
    environ = os.environ if environ is None else environ
    path = Path(env_path)
    from_file = parse_env(path.read_text(encoding="utf-8")) if path.is_file() else {}

    def pick(name: str) -> str:
        return environ.get(name) or from_file.get(name, "")

    key_id, secret = pick(KEY_ID_VAR), pick(SECRET_VAR)
    missing = [n for n, v in ((KEY_ID_VAR, key_id), (SECRET_VAR, secret)) if not v]
    if missing:
        raise MissingCredentials(missing)
    return Credentials(key_id=key_id, secret_key=secret)


# ---------------------------------------------------------------------------
# settings.toml
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AlpacaSettings:
    requests_per_minute: int = 120
    page_limit: int = 10000
    sip_delay_minutes: int = 16
    refetch_days: int = 3
    max_retries: int = 5


@dataclass(frozen=True)
class ExpectedSplit:
    symbol: str
    date: str
    ratio: float


@dataclass(frozen=True)
class AuditSettings:
    split_factor_tol: float = 0.005
    split_return_sum_tol: float = 0.02
    split_tol: float = 0.35
    max_abs_adj_return: float = 0.40
    expected_reverse_splits: tuple[ExpectedSplit, ...] = ()


@dataclass(frozen=True)
class Settings:
    symbols: tuple[str, ...]
    data_dir: Path
    history_start: str
    alpaca: AlpacaSettings
    audit: AuditSettings


def load_settings(path: str | Path = "config/settings.toml") -> Settings:
    p = Path(path)
    if not p.is_file():
        raise SettingsMissing(
            f"{p} 이 없습니다. config/settings.example.toml 을 {p.name} 으로 복사하세요."
        )
    raw = tomllib.loads(p.read_text(encoding="utf-8"))
    general = raw.get("general", {})
    alp = raw.get("alpaca", {})
    aud = raw.get("audit", {})
    expected = tuple(
        ExpectedSplit(e["symbol"], e["date"], float(e["ratio"]))
        for e in aud.get("expected_reverse_splits", [])
    )
    alpaca_defaults = AlpacaSettings()
    audit_defaults = AuditSettings()
    return Settings(
        symbols=tuple(general.get("symbols", ["SOXL", "SOXS"])),
        data_dir=Path(general.get("data_dir", "data")),
        history_start=general.get("history_start", "2016-01-01"),
        alpaca=AlpacaSettings(
            requests_per_minute=int(alp.get("requests_per_minute", alpaca_defaults.requests_per_minute)),
            page_limit=int(alp.get("page_limit", alpaca_defaults.page_limit)),
            sip_delay_minutes=int(alp.get("sip_delay_minutes", alpaca_defaults.sip_delay_minutes)),
            refetch_days=int(alp.get("refetch_days", alpaca_defaults.refetch_days)),
            max_retries=int(alp.get("max_retries", alpaca_defaults.max_retries)),
        ),
        audit=AuditSettings(
            split_factor_tol=float(aud.get("split_factor_tol", audit_defaults.split_factor_tol)),
            split_return_sum_tol=float(aud.get("split_return_sum_tol", audit_defaults.split_return_sum_tol)),
            split_tol=float(aud.get("split_tol", audit_defaults.split_tol)),
            max_abs_adj_return=float(aud.get("max_abs_adj_return", audit_defaults.max_abs_adj_return)),
            expected_reverse_splits=expected,
        ),
    )
