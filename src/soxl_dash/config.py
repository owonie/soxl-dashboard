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
    env_path: str | Path | None = ".env",
    environ: Mapping[str, str] | None = None,
) -> Credentials:
    """이미 설정된(비어 있지 않은) 환경 변수가 .env 보다 우선한다. env_path 가 None 이면 환경 변수만 쓴다."""
    environ = os.environ if environ is None else environ
    path = Path(env_path) if env_path is not None else None
    from_file = parse_env(path.read_text(encoding="utf-8")) if path is not None and path.is_file() else {}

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
class ChartSettings:
    default_symbol: str = "SOXL"
    default_timeframe: str = "5Min"
    default_range: str = "5d"
    include_extended: bool = True
    sma: tuple[int, ...] = (5, 20, 60, 120)
    ema: tuple[int, ...] = ()
    up_color: str = "#ef6b6b"
    down_color: str = "#5b9bd5"
    warmup_multiple: int = 5
    vwap_on: bool = True
    vwap_anchor: str = "regular"
    bollinger_on: bool = False
    bollinger_n: int = 20
    bollinger_k: float = 2.0
    rsi_on: bool = True
    rsi_n: int = 14
    macd_on: bool = True
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    volume_on: bool = True
    prev_close: bool = True
    day_high_low: bool = True
    premarket_high_low: bool = False
    timeframes: tuple[str, ...] = ("1Min", "5Min", "15Min", "30Min", "60Min", "1Day")


@dataclass(frozen=True)
class OrderSettings:
    amount_krw: int = 1_000_000
    usd_krw: float = 1500.0
    stop_loss: float = 0.034
    take_profits: tuple[float, ...] = (0.06, 0.10, 0.15)


@dataclass(frozen=True)
class Settings:
    symbols: tuple[str, ...]
    data_dir: Path
    history_start: str
    alpaca: AlpacaSettings
    audit: AuditSettings
    chart: ChartSettings = ChartSettings()
    order: OrderSettings = OrderSettings()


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
    ch = raw.get("chart", {})
    cd = ChartSettings()
    vw, bb, rs, mc = ch.get("vwap", {}), ch.get("bollinger", {}), ch.get("rsi", {}), ch.get("macd", {})
    lines = ch.get("lines", {})
    od = raw.get("order", {})
    od_d = OrderSettings()
    chart = ChartSettings(
        default_symbol=ch.get("default_symbol", cd.default_symbol),
        default_timeframe=ch.get("default_timeframe", cd.default_timeframe),
        default_range=ch.get("default_range", cd.default_range),
        include_extended=bool(ch.get("include_extended", cd.include_extended)),
        sma=tuple(int(x) for x in ch.get("sma", cd.sma)),
        ema=tuple(int(x) for x in ch.get("ema", cd.ema)),
        up_color=ch.get("up_color", cd.up_color),
        down_color=ch.get("down_color", cd.down_color),
        warmup_multiple=int(ch.get("warmup_multiple", cd.warmup_multiple)),
        vwap_on=bool(vw.get("on", cd.vwap_on)),
        vwap_anchor=vw.get("anchor", cd.vwap_anchor),
        bollinger_on=bool(bb.get("on", cd.bollinger_on)),
        bollinger_n=int(bb.get("n", cd.bollinger_n)),
        bollinger_k=float(bb.get("k", cd.bollinger_k)),
        rsi_on=bool(rs.get("on", cd.rsi_on)),
        rsi_n=int(rs.get("n", cd.rsi_n)),
        macd_on=bool(mc.get("on", cd.macd_on)),
        macd_fast=int(mc.get("fast", cd.macd_fast)),
        macd_slow=int(mc.get("slow", cd.macd_slow)),
        macd_signal=int(mc.get("signal", cd.macd_signal)),
        prev_close=bool(lines.get("prev_close", cd.prev_close)),
        day_high_low=bool(lines.get("day_high_low", cd.day_high_low)),
        premarket_high_low=bool(lines.get("premarket_high_low", cd.premarket_high_low)),
        timeframes=tuple(ch.get("timeframes", cd.timeframes)),
    )
    order = OrderSettings(
        amount_krw=int(od.get("amount_krw", od_d.amount_krw)),
        usd_krw=float(od.get("usd_krw", od_d.usd_krw)),
        stop_loss=float(od.get("stop_loss", od_d.stop_loss)),
        take_profits=tuple(float(x) for x in od.get("take_profits", od_d.take_profits)),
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
        chart=chart,
        order=order,
    )
