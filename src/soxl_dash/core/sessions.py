"""세션 라벨과 거래일. 파일과 네트워크를 모른다. 입력은 DataFrame과 캘린더 DataFrame이다."""
from __future__ import annotations

import numpy as np
import pandas as pd

ET = "America/New_York"

PRE_OPEN_MIN = 4 * 60
REGULAR_OPEN_MIN = 9 * 60 + 30
REGULAR_CLOSE_MIN = 16 * 60
AFTER_END_MIN = 20 * 60
EARLY_CLOSE_MIN = 13 * 60
EARLY_AFTER_END_MIN = 17 * 60

CALENDAR_COLUMNS = ["date", "open_utc", "close_utc", "is_early_close"]


def make_calendar(dates, early=()) -> pd.DataFrame:
    """거래일 목록으로 캘린더를 만든다. date 는 시간대 없는 자정(ET 날짜)이다."""
    d = pd.DatetimeIndex(pd.to_datetime(list(dates))).normalize()
    early_set = set(pd.to_datetime(list(early)).normalize())
    is_early = np.array([x in early_set for x in d], dtype=bool)
    open_utc = [pd.Timestamp(f"{x:%Y-%m-%d} 09:30", tz=ET).tz_convert("UTC") for x in d]
    close_utc = [
        pd.Timestamp(f"{x:%Y-%m-%d} {'13:00' if e else '16:00'}", tz=ET).tz_convert("UTC")
        for x, e in zip(d, is_early)
    ]
    return pd.DataFrame(
        {
            "date": d.astype("datetime64[ns]"),
            "open_utc": pd.DatetimeIndex(open_utc).astype("datetime64[ns, UTC]"),
            "close_utc": pd.DatetimeIndex(close_utc).astype("datetime64[ns, UTC]"),
            "is_early_close": is_early,
        }
    )


def _et_date_and_minute(index_et: pd.DatetimeIndex) -> tuple[np.ndarray, np.ndarray]:
    dates = index_et.tz_localize(None).normalize().values.astype("datetime64[ns]")
    minutes = (index_et.hour * 60 + index_et.minute).to_numpy()
    return dates, minutes


def assign_trading_date(index_et: pd.DatetimeIndex, trading_dates) -> pd.Series:
    """봉 시작 시각(ET)마다 거래일을 붙인다.

    20:00 이후의 봉은 그 날짜보다 뒤의 첫 거래일, 그 밖의 봉은 그 날짜를 포함해 이후 첫 거래일이다.
    캘린더 끝을 넘으면 NaT.
    """
    td = pd.DatetimeIndex(pd.to_datetime(trading_dates)).normalize().sort_values().values.astype("datetime64[ns]")
    dates, minutes = _et_date_and_minute(index_et)
    left = np.searchsorted(td, dates, side="left")
    right = np.searchsorted(td, dates, side="right")
    pos = np.where(minutes >= AFTER_END_MIN, right, left)
    valid = pos < len(td)
    out = np.full(len(index_et), np.datetime64("NaT", "ns"), dtype="datetime64[ns]")
    out[valid] = td[pos[valid]]
    return pd.Series(out, index=index_et, name="trading_date")


def assign_sessions(index_et: pd.DatetimeIndex, calendar: pd.DataFrame) -> np.ndarray:
    """pre / regular / after / overnight. 조기 폐장일은 13:00, 17:00에서 끊긴다. 캘린더에 없는 날짜는 overnight."""
    cal_dates = pd.DatetimeIndex(calendar["date"]).normalize().values.astype("datetime64[ns]")
    early_dates = pd.DatetimeIndex(calendar.loc[calendar["is_early_close"], "date"]).normalize().values.astype(
        "datetime64[ns]"
    )
    dates, m = _et_date_and_minute(index_et)
    is_trading = np.isin(dates, cal_dates)
    is_early = np.isin(dates, early_dates)
    close_min = np.where(is_early, EARLY_CLOSE_MIN, REGULAR_CLOSE_MIN)
    after_end = np.where(is_early, EARLY_AFTER_END_MIN, AFTER_END_MIN)
    out = np.select(
        [
            is_trading & (m >= PRE_OPEN_MIN) & (m < REGULAR_OPEN_MIN),
            is_trading & (m >= REGULAR_OPEN_MIN) & (m < close_min),
            is_trading & (m >= close_min) & (m < after_end),
        ],
        ["pre", "regular", "after"],
        default="overnight",
    )
    return out.astype(object)
