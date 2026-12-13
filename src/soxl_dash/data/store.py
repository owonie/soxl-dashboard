"""Parquet 저장소. 파일을 읽고 쓰는 일은 이 모듈이 한다."""
from __future__ import annotations

import hashlib
import os
import warnings
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from soxl_dash.core.resample import resample_bars
from soxl_dash.core.sessions import ET, assign_sessions, assign_trading_date

BAR_COLUMNS = ["ts", "open", "high", "low", "close", "volume", "trade_count", "vwap", "feed", "fetched_at"]
_VALUE_COLUMNS = ["open", "high", "low", "close", "volume", "trade_count", "vwap"]
DAILY_COLUMNS = ["date", "open", "high", "low", "close", "volume", "adj_close", "adj_factor"]
HASH_KEY = b"adj_factor_hash"


@dataclass(frozen=True)
class WriteResult:
    new: int
    changed: int


@dataclass(frozen=True)
class DailyResult:
    hash: str
    previous_hash: str | None
    changed_hash: bool


def _atomic_write(table: pa.Table, path: Path) -> None:
    """임시 파일에 쓴 뒤 이름을 바꾼다. 중간에 실패해도 기존 파일은 그대로다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        pq.write_table(table, tmp)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def _normalise_bars(df: pd.DataFrame) -> pd.DataFrame:
    missing = [c for c in BAR_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"봉 DataFrame에 열이 없습니다: {missing}")
    out = df[BAR_COLUMNS].copy()
    out["ts"] = pd.DatetimeIndex(out["ts"]).tz_convert("UTC").astype("datetime64[ns, UTC]")
    out["fetched_at"] = pd.DatetimeIndex(out["fetched_at"]).tz_convert("UTC").astype("datetime64[ns, UTC]")
    for c in ("open", "high", "low", "close", "volume", "vwap"):
        out[c] = out[c].astype("float64")
    out["trade_count"] = out["trade_count"].astype("int64")
    out["feed"] = out["feed"].astype(str)
    return out


class Store:
    def __init__(self, data_dir: str | Path) -> None:
        self.root = Path(data_dir)

    # ---- 1분봉 ------------------------------------------------------------

    def _bars_path(self, symbol: str, year: int) -> Path:
        return self.root / "bars_1m" / f"symbol={symbol}" / f"year={year}" / "part.parquet"

    def _bar_years(self, symbol: str) -> list[int]:
        base = self.root / "bars_1m" / f"symbol={symbol}"
        if not base.is_dir():
            return []
        return sorted(int(p.name.split("=")[1]) for p in base.glob("year=*") if (p / "part.parquet").is_file())

    def write_bars(self, symbol: str, df: pd.DataFrame) -> WriteResult:
        bars = _normalise_bars(df)
        if not (bars["feed"] == "sip").all():
            raise ValueError("feed 가 sip 인 봉만 저장합니다")
        new_total = changed_total = 0
        for year, part in bars.groupby(bars["ts"].dt.year):
            path = self._bars_path(symbol, int(year))
            existing = pd.read_parquet(path) if path.is_file() else bars.iloc[0:0]
            existing = _normalise_bars(existing) if len(existing) else existing
            combined = pd.concat([existing, part], ignore_index=True)
            combined = combined.sort_values(["ts", "fetched_at"], kind="stable")
            final = combined.drop_duplicates("ts", keep="last").reset_index(drop=True)
            if len(existing):
                old = existing.drop_duplicates("ts", keep="last").set_index("ts")
                cur = final.set_index("ts")
                is_new = ~cur.index.isin(old.index)
                both = cur.index[~is_new]
                a = cur.loc[both, _VALUE_COLUMNS].to_numpy(dtype="float64")
                b = old.loc[both, _VALUE_COLUMNS].to_numpy(dtype="float64")
                changed = int((a != b).any(axis=1).sum())
                new = int(is_new.sum())
            else:
                new, changed = len(final), 0
            _atomic_write(pa.Table.from_pandas(final, preserve_index=False), path)
            new_total += new
            changed_total += changed
        return WriteResult(new=new_total, changed=changed_total)

    def load_all_bars_raw(self, symbol: str) -> pd.DataFrame:
        """중복 제거 없이 저장된 1분봉 전체(감사용). 열은 BAR_COLUMNS."""
        frames = [pd.read_parquet(self._bars_path(symbol, y)) for y in self._bar_years(symbol)]
        if not frames:
            return pd.DataFrame({c: pd.Series(dtype="float64") for c in BAR_COLUMNS})
        return pd.concat(frames, ignore_index=True)

    def last_ts(self, symbol: str) -> pd.Timestamp | None:
        years = self._bar_years(symbol)
        if not years:
            return None
        ts = pd.read_parquet(self._bars_path(symbol, years[-1]), columns=["ts"])["ts"]
        return ts.max()

    # ---- 일봉과 조정 계수 ------------------------------------------------------

    def _daily_path(self, symbol: str) -> Path:
        return self.root / "daily" / f"symbol={symbol}" / "part.parquet"

    @staticmethod
    def adj_factor_hash(daily: pd.DataFrame) -> str:
        """날짜순 adj_factor 전체를 소수 10자리로 반올림해 sha256 으로 만든다."""
        d = daily.sort_values("date")
        lines = [f"{pd.Timestamp(t):%Y-%m-%d}:{f:.10f}" for t, f in zip(d["date"], d["adj_factor"])]
        return hashlib.sha256("\n".join(lines).encode()).hexdigest()

    def write_daily(self, symbol: str, raw: pd.DataFrame, adjusted: pd.DataFrame) -> DailyResult:
        """raw: date, open, high, low, close, volume. adjusted: date, close (adjustment=all)."""
        daily = raw[["date", "open", "high", "low", "close", "volume"]].copy()
        daily["date"] = pd.to_datetime(daily["date"]).astype("datetime64[ns]")
        adj = adjusted[["date", "close"]].rename(columns={"close": "adj_close"}).copy()
        adj["date"] = pd.to_datetime(adj["date"]).astype("datetime64[ns]")
        daily = daily.merge(adj, on="date", how="left").sort_values("date").reset_index(drop=True)
        for c in ("open", "high", "low", "close", "volume", "adj_close"):
            daily[c] = daily[c].astype("float64")
        daily["adj_factor"] = daily["adj_close"] / daily["close"]
        digest = self.adj_factor_hash(daily)
        path = self._daily_path(symbol)
        previous = None
        if path.is_file():
            meta = pq.read_schema(path).metadata or {}
            previous = meta.get(HASH_KEY, b"").decode() or None
        table = pa.Table.from_pandas(daily[DAILY_COLUMNS], preserve_index=False)
        table = table.replace_schema_metadata({**(table.schema.metadata or {}), HASH_KEY: digest.encode()})
        _atomic_write(table, path)
        return DailyResult(hash=digest, previous_hash=previous, changed_hash=previous is not None and previous != digest)

    def load_daily(self, symbol: str, start, end, adjusted: bool = False) -> pd.DataFrame:
        path = self._daily_path(symbol)
        if not path.is_file():
            raise FileNotFoundError(f"{symbol} 일봉이 없습니다. backfill 을 먼저 실행하세요: {path}")
        d = pd.read_parquet(path)
        d["date"] = pd.to_datetime(d["date"]).astype("datetime64[ns]")
        d = d[(d["date"] >= pd.Timestamp(start)) & (d["date"] <= pd.Timestamp(end))].set_index("date")
        d = d.sort_index()
        if adjusted:
            f = d["adj_factor"]
            for c in ("open", "high", "low", "close"):
                d[c] = d[c] * f
            d["volume"] = d["volume"] / f
        return d

    # ---- 캘린더와 기업 행위 ----------------------------------------------------

    def write_calendar(self, calendar: pd.DataFrame) -> None:
        cal = calendar[["date", "open_utc", "close_utc", "is_early_close"]].copy()
        cal["date"] = pd.to_datetime(cal["date"]).astype("datetime64[ns]")
        _atomic_write(pa.Table.from_pandas(cal.sort_values("date").reset_index(drop=True), preserve_index=False),
                      self.root / "calendar.parquet")

    def load_calendar(self) -> pd.DataFrame:
        path = self.root / "calendar.parquet"
        if not path.is_file():
            raise FileNotFoundError(f"calendar.parquet 이 없습니다. backfill 을 먼저 실행하세요: {path}")
        cal = pd.read_parquet(path)
        cal["date"] = pd.to_datetime(cal["date"]).astype("datetime64[ns]")
        return cal

    def write_corporate_actions(self, actions: pd.DataFrame) -> None:
        _atomic_write(pa.Table.from_pandas(actions.reset_index(drop=True), preserve_index=False),
                      self.root / "corporate_actions.parquet")

    def load_corporate_actions(self) -> pd.DataFrame:
        path = self.root / "corporate_actions.parquet"
        if not path.is_file():
            raise FileNotFoundError(f"corporate_actions.parquet 이 없습니다. backfill 을 먼저 실행하세요: {path}")
        return pd.read_parquet(path)

    # ---- 읽기 ----------------------------------------------------------------

    LOAD_COLUMNS = ["open", "high", "low", "close", "volume", "vwap", "trade_count", "trading_date", "session"]

    @staticmethod
    def _bounds(start, end) -> tuple[pd.Timestamp, pd.Timestamp]:
        """날짜만 주면 ET 날짜 전체(양 끝 포함), 시각을 주면 그 시각까지. 반환: (포함 시작, 제외 끝) UTC."""
        s = pd.Timestamp(start)
        e = pd.Timestamp(end)
        s = s.tz_localize(ET) if s.tzinfo is None else s
        date_only = e.tzinfo is None and e == e.normalize()
        e = e.tz_localize(ET) if e.tzinfo is None else e
        e = e + pd.Timedelta(days=1) if date_only else e + pd.Timedelta(nanoseconds=1)
        return s.tz_convert("UTC"), e.tz_convert("UTC")

    def load_bars(
        self,
        symbol: str,
        start,
        end,
        sessions=("pre", "regular", "after"),
        adjusted: bool = False,
        minutes: int = 1,
    ) -> pd.DataFrame:
        """읽는 길은 이 함수 하나다. 봉인 구간 제한은 없다(요구사항 7.5)."""
        lo, hi = self._bounds(start, end)
        empty = pd.DataFrame(
            {c: pd.Series(dtype="float64") for c in self.LOAD_COLUMNS},
            index=pd.DatetimeIndex([], tz=ET, name="ts"),
        )
        frames = []
        for year in range(lo.year, hi.year + 1):
            path = self._bars_path(symbol, year)
            if path.is_file():
                part = pd.read_parquet(path, columns=["ts", "open", "high", "low", "close", "volume", "vwap", "trade_count"])
                frames.append(part[(part["ts"] >= lo) & (part["ts"] < hi)])
        if not frames:
            return empty
        raw = pd.concat(frames, ignore_index=True).sort_values("ts")
        if raw.empty:
            return empty
        calendar = self.load_calendar()
        index = pd.DatetimeIndex(raw["ts"]).tz_convert(ET).rename("ts")
        df = raw.drop(columns="ts").set_index(index)
        df["trading_date"] = assign_trading_date(index, calendar["date"]).to_numpy()
        df["session"] = assign_sessions(index, calendar)
        df = df[df["session"].isin(list(sessions))]
        if adjusted:
            df = self._apply_adjustment(symbol, df)
        df = df[self.LOAD_COLUMNS]
        if minutes > 1:
            early = calendar.loc[calendar["is_early_close"], "date"]
            df = resample_bars(df, minutes, early)
        return df

    def load_bars_with_warmup(
        self,
        symbol: str,
        start,
        end,
        sessions=("pre", "regular", "after"),
        adjusted: bool = False,
        minutes: int = 1,
        warmup: int = 0,
    ) -> tuple[pd.DataFrame, pd.Timestamp]:
        """보이는 구간(start~end)과 그 앞의 워밍업 봉을 함께 읽는다. (봉, 보이는 구간의 시작 시각)을 돌려준다.

        워밍업은 start 이전의 봉이 warmup 개 이상이 될 때까지 거래일을 5일씩 거슬러 읽는다.
        """
        visible_start = pd.Timestamp(start).tz_localize(ET) if pd.Timestamp(start).tzinfo is None else pd.Timestamp(start)
        visible = self.load_bars(symbol, start, end, sessions, adjusted, minutes)
        if warmup <= 0:
            return visible, visible_start
        days = pd.DatetimeIndex(self.load_calendar()["date"])
        earlier = days[days < visible_start.tz_localize(None).normalize()]
        parts: list[pd.DataFrame] = []
        have, taken = 0, 0
        while have < warmup and taken < len(earlier):
            chunk = earlier[max(len(earlier) - taken - 5, 0): len(earlier) - taken]
            taken += len(chunk)
            part = self.load_bars(symbol, chunk[0], chunk[-1], sessions, adjusted, minutes)
            parts.insert(0, part)
            have += len(part)
        if not parts:
            return visible, visible_start
        return pd.concat([*parts, visible]).sort_index(), visible_start

    def _apply_adjustment(self, symbol: str, df: pd.DataFrame) -> pd.DataFrame:
        try:
            daily = self.load_daily(symbol, "1900-01-01", "2200-01-01")
            factor = daily["adj_factor"]
        except FileNotFoundError:
            factor = pd.Series(dtype="float64", index=pd.DatetimeIndex([], name="date"))
        f = pd.Series(df["trading_date"]).map(factor).to_numpy(dtype="float64")
        if np.isnan(f).any():
            warnings.warn(
                f"{symbol}: adj_factor 가 없는 거래일의 봉 {int(np.isnan(f).sum())}개는 조정 가격이 NaN 입니다.",
                UserWarning,
                stacklevel=3,
            )
        out = df.copy()
        for c in ("open", "high", "low", "close", "vwap"):
            out[c] = out[c] * f
        out["volume"] = out["volume"] / f
        return out
