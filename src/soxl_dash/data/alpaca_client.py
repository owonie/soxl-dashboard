"""Alpaca 를 부르는 유일한 파일. 반환은 항상 우리 스키마의 DataFrame이다.

페이지 이어 받기와 429/504 의 SDK 자체 재시도(3초 간격 3번)는 alpaca-py 0.45.0 이 한다.
우리는 종목·월 한 단위를 SDK 호출 한 번으로 받고, 실패 분류(classify)만 제공한다.
"""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Protocol

import pandas as pd
import requests
from alpaca.common.exceptions import APIError
from alpaca.common.enums import Sort
from alpaca.data.enums import Adjustment, CorporateActionsType, DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.historical.corporate_actions import CorporateActionsClient
from alpaca.data.requests import CorporateActionsRequest, StockBarsRequest
from alpaca.data.timeframe import TimeFrame
from alpaca.trading.client import TradingClient
from alpaca.trading.requests import GetCalendarRequest

from soxl_dash.config import Credentials
from soxl_dash.data.retry import RetryDecision, parse_reset_wait

ET = "America/New_York"
BAR_COLUMNS = ["ts", "open", "high", "low", "close", "volume", "trade_count", "vwap", "feed", "fetched_at"]
DAILY_COLUMNS = ["date", "open", "high", "low", "close", "volume"]
CALENDAR_COLUMNS = ["date", "open_utc", "close_utc", "is_early_close"]
CORPORATE_COLUMNS = ["symbol", "type", "ex_date", "process_date", "old_rate", "new_rate", "raw_json"]
CORPORATE_PAGE_LIMIT = 1000  # SDK 는 이 응답의 페이지를 합치지 못한다. 이 수에 닿으면 잘렸을 수 있다.


class MarketDataSource(Protocol):
    def fetch_bars(self, symbol: str, start: pd.Timestamp, end: pd.Timestamp, feed: str = "sip") -> pd.DataFrame: ...
    def fetch_daily(self, symbol: str, adjustment: str, start: str) -> pd.DataFrame: ...
    def fetch_calendar(self, start: str, end: str) -> pd.DataFrame: ...
    def fetch_corporate_actions(self, symbols: list[str], start: str) -> pd.DataFrame: ...


def classify(exc: Exception) -> RetryDecision:
    """SDK 예외를 재시도 결정으로 바꾼다. 응답 본문은 읽지 않고 상태 코드와 헤더만 본다."""
    if isinstance(exc, APIError):
        status = exc.status_code
        if status == 429:
            response = exc.response
            headers = response.headers if response is not None else None
            return RetryDecision("rate_limit", parse_reset_wait(headers, time.time()))
        if status is not None and status >= 500:
            return RetryDecision("transient")
        return RetryDecision("fatal")
    if isinstance(exc, requests.exceptions.RequestException):
        return RetryDecision("transient")
    return RetryDecision("fatal")


def is_subscription_error(exc: Exception) -> bool:
    """403: 구독 범위 밖(무료 플랜에서 최근 15분 SIP 를 요청한 경우 등)."""
    return isinstance(exc, APIError) and exc.status_code == 403


def describe_error(exc: Exception) -> str:
    """화면과 기록에 남길 짧은 설명. 응답 본문과 메시지는 넣지 않는다."""
    if isinstance(exc, APIError):
        return f"APIError {exc.status_code}"
    return type(exc).__name__


def _empty(columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame({c: pd.Series(dtype="float64") for c in columns})


class AlpacaSource:
    def __init__(
        self,
        credentials: Credentials,
        sip_delay_minutes: int = 16,
        clock: Callable[[], pd.Timestamp] = lambda: pd.Timestamp.now(tz="UTC"),
        paper: bool = True,
    ) -> None:
        self._data = StockHistoricalDataClient(credentials.key_id, credentials.secret_key)
        self._corp = CorporateActionsClient(credentials.key_id, credentials.secret_key)
        self._trading = TradingClient(credentials.key_id, credentials.secret_key, paper=paper)
        self._delay = pd.Timedelta(minutes=sip_delay_minutes)
        self._clock = clock

    def _cap_end(self, end: pd.Timestamp, feed: str = "sip") -> pd.Timestamp:
        """무료 플랜은 최근 15분의 SIP 를 못 받는다. IEX 는 자르지 않는다."""
        return pd.Timestamp(end) if feed == "iex" else min(pd.Timestamp(end), self._clock() - self._delay)

    def _bars(self, symbol: str, timeframe: TimeFrame, adjustment: Adjustment, start, end, feed: str = "sip"):
        req = StockBarsRequest(
            symbol_or_symbols=symbol,
            timeframe=timeframe,
            start=pd.Timestamp(start).to_pydatetime(),
            end=self._cap_end(end, feed).to_pydatetime(),
            adjustment=adjustment,
            feed=DataFeed.IEX if feed == "iex" else DataFeed.SIP,
            sort=Sort.ASC,
        )
        return self._data.get_stock_bars(req).data.get(symbol, [])

    def fetch_bars(self, symbol: str, start: pd.Timestamp, end: pd.Timestamp, feed: str = "sip") -> pd.DataFrame:
        """feed="iex" 는 최근 15분(잠정)용이다. end 를 SIP 지연으로 자르지 않는다. 저장소에는 쓰지 않는다."""
        bars = self._bars(symbol, TimeFrame.Minute, Adjustment.RAW, start, end, feed)
        if not bars:
            return _empty(BAR_COLUMNS)
        fetched = self._clock()
        return pd.DataFrame(
            {
                "ts": pd.DatetimeIndex([pd.Timestamp(b.timestamp) for b in bars]).tz_convert("UTC"),
                "open": [b.open for b in bars],
                "high": [b.high for b in bars],
                "low": [b.low for b in bars],
                "close": [b.close for b in bars],
                "volume": [b.volume for b in bars],
                "trade_count": [int(b.trade_count or 0) for b in bars],
                "vwap": [b.vwap if b.vwap is not None else float("nan") for b in bars],
                "feed": feed,
                "fetched_at": fetched,
            }
        )[BAR_COLUMNS]

    def fetch_daily(self, symbol: str, adjustment: str, start: str) -> pd.DataFrame:
        adj = Adjustment.RAW if adjustment == "raw" else Adjustment.ALL
        bars = self._bars(symbol, TimeFrame.Day, adj, pd.Timestamp(start, tz="UTC"), self._clock())
        if not bars:
            return _empty(DAILY_COLUMNS)
        dates = [pd.Timestamp(b.timestamp).tz_convert(ET).tz_localize(None).normalize() for b in bars]
        return pd.DataFrame(
            {
                "date": pd.DatetimeIndex(dates).astype("datetime64[ns]"),
                "open": [b.open for b in bars],
                "high": [b.high for b in bars],
                "low": [b.low for b in bars],
                "close": [b.close for b in bars],
                "volume": [b.volume for b in bars],
            }
        )

    def fetch_calendar(self, start: str, end: str) -> pd.DataFrame:
        days = self._trading.get_calendar(
            GetCalendarRequest(start=pd.Timestamp(start).date(), end=pd.Timestamp(end).date())
        )
        if not days:
            return _empty(CALENDAR_COLUMNS)
        # open/close 는 시간대 없는 ET 현지 시각이다
        opens = [pd.Timestamp(d.open).tz_localize(ET).tz_convert("UTC") for d in days]
        closes = [pd.Timestamp(d.close).tz_localize(ET).tz_convert("UTC") for d in days]
        early = [(d.close.hour * 60 + d.close.minute) < 16 * 60 for d in days]
        return pd.DataFrame(
            {
                "date": pd.DatetimeIndex([pd.Timestamp(d.date) for d in days]).astype("datetime64[ns]"),
                "open_utc": pd.DatetimeIndex(opens).astype("datetime64[ns, UTC]"),
                "close_utc": pd.DatetimeIndex(closes).astype("datetime64[ns, UTC]"),
                "is_early_close": early,
            }
        )

    def fetch_corporate_actions(self, symbols: list[str], start: str) -> pd.DataFrame:
        req = CorporateActionsRequest(
            symbols=symbols,
            types=[
                CorporateActionsType.REVERSE_SPLIT,
                CorporateActionsType.FORWARD_SPLIT,
                CorporateActionsType.CASH_DIVIDEND,
            ],
            start=pd.Timestamp(start).date(),
            end=self._clock().date(),
            limit=CORPORATE_PAGE_LIMIT,
        )
        data = self._corp.get_corporate_actions(req).data
        rows = []
        for plural, items in data.items():
            for item in items:
                dump = item.model_dump(mode="json")
                rows.append(
                    {
                        "symbol": dump.get("symbol"),
                        "type": plural[:-1] if plural.endswith("s") else plural,
                        "ex_date": pd.Timestamp(dump["ex_date"]) if dump.get("ex_date") else pd.NaT,
                        "process_date": pd.Timestamp(dump["process_date"]) if dump.get("process_date") else pd.NaT,
                        "old_rate": dump.get("old_rate", float("nan")),
                        "new_rate": dump.get("new_rate", float("nan")),
                        "raw_json": json.dumps(dump, ensure_ascii=False, sort_keys=True),
                    }
                )
        if len(rows) >= CORPORATE_PAGE_LIMIT:
            raise RuntimeError(
                f"기업 행위가 {CORPORATE_PAGE_LIMIT}건 이상이라 잘렸을 수 있습니다. 기간이나 종목을 나눠 받으세요."
            )
        if not rows:
            return _empty(CORPORATE_COLUMNS)
        out = pd.DataFrame(rows)[CORPORATE_COLUMNS]
        out["ex_date"] = out["ex_date"].astype("datetime64[ns]")
        out["process_date"] = out["process_date"].astype("datetime64[ns]")
        out["old_rate"] = out["old_rate"].astype("float64")
        out["new_rate"] = out["new_rate"].astype("float64")
        return out.sort_values(["ex_date", "symbol", "type"]).reset_index(drop=True)
