"""네트워크 없는 MarketDataSource 대역."""
from __future__ import annotations

import pandas as pd

from soxl_dash.config import AlpacaSettings, AuditSettings, Settings
from soxl_dash.core.sessions import make_calendar

from .helpers import daily_frames, minute_bars


class FakeSource:
    def __init__(self, bars=None, fail_plan=None, daily=None, calendar=None, corporate=None, iex_bars=None,
                 fail_feed=None):
        self.bars = bars or {}            # symbol -> DataFrame (ts UTC ...)
        self.fail_plan = fail_plan or {}  # (symbol, "YYYY-MM") -> list of exceptions to raise first
        self.bar_calls: list[tuple[str, pd.Timestamp, pd.Timestamp]] = []
        self.feed_calls: list[str] = []
        self.daily_calls: list[tuple[str, str]] = []
        self.calendar_calls: list[tuple[str, str]] = []
        self.corporate_calls: list[tuple] = []
        self.iex_bars = iex_bars or {}
        self.fail_feed = fail_feed or {}  # feed -> list of exceptions to raise first
        self._daily = daily
        self._calendar = calendar
        self._corporate = corporate

    def fetch_bars(self, symbol, start, end, feed="sip"):
        self.bar_calls.append((symbol, pd.Timestamp(start), pd.Timestamp(end)))
        self.feed_calls.append(feed)
        plan_f = self.fail_feed.get(feed)
        if plan_f:
            raise plan_f.pop(0)
        if feed == "iex":
            df = self.iex_bars.get(symbol)
            if df is None or df.empty:
                return _empty_bars()
            m = (df["ts"] >= pd.Timestamp(start)) & (df["ts"] <= pd.Timestamp(end))
            return df[m].assign(feed="iex").reset_index(drop=True)
        key = (symbol, f"{pd.Timestamp(start):%Y-%m}")
        plan = self.fail_plan.get(key)
        if plan:
            raise plan.pop(0)
        df = self.bars.get(symbol)
        if df is None or df.empty:
            return _empty_bars()
        m = (df["ts"] >= pd.Timestamp(start)) & (df["ts"] <= pd.Timestamp(end))
        return df[m].reset_index(drop=True)

    def fetch_daily(self, symbol, adjustment, start):
        self.daily_calls.append((symbol, adjustment))
        if self._daily is not None:
            return self._daily(symbol, adjustment)
        raw, adj = daily_frames(["2026-12-01", "2026-12-02"], [50.0, 51.0])
        return raw if adjustment == "raw" else adj

    def fetch_calendar(self, start, end):
        self.calendar_calls.append((start, end))
        if self._calendar is not None:
            return self._calendar
        return make_calendar(["2026-12-01", "2026-12-02", "2026-12-03"])

    def fetch_corporate_actions(self, symbols, start):
        self.corporate_calls.append((tuple(symbols), start))
        if self._corporate is not None:
            return self._corporate
        return pd.DataFrame(
            {c: pd.Series(dtype="float64") for c in
             ["symbol", "type", "ex_date", "process_date", "old_rate", "new_rate", "raw_json"]}
        )


def _empty_bars():
    return pd.DataFrame({c: pd.Series(dtype="float64") for c in
                         ["ts", "open", "high", "low", "close", "volume", "trade_count", "vwap", "feed", "fetched_at"]})


def settings(symbols=("SOXL", "SOXS"), **alpaca) -> Settings:
    return Settings(
        symbols=tuple(symbols),
        data_dir=__import__("pathlib").Path("data"),
        history_start="2016-01-01",
        alpaca=AlpacaSettings(**alpaca),
        audit=AuditSettings(),
    )


def month_bars(symbol_seed: int, days: list[str]) -> pd.DataFrame:
    parts = [minute_bars(d, "09:30", "09:35", seed=symbol_seed + i) for i, d in enumerate(days)]
    return pd.concat(parts, ignore_index=True)


class NoSleep:
    def __init__(self):
        self.calls: list[float] = []

    def __call__(self, s):
        self.calls.append(s)


class FakeLimiter:
    def __init__(self):
        self.recorded: list[int] = []
        self.waits = 0

    def wait(self):
        self.waits += 1

    def record(self, n=1):
        self.recorded.append(n)
