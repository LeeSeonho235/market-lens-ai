"""거래일 캘린더와 사건 기준일(T0) 정렬.

규칙 (PLAN §6)
- 거래일 09:30 이전 발표  → 당일
- 거래일 09:30~폐장 전 발표 → 당일 (장중 발표)
- 폐장(통상 16:00, 조기 13:00) 이후 또는 휴장일 → 다음 거래일
- 발표 시각 모름          → 당일(휴장일이면 다음 거래일), time_known=False
거래일 목록은 SPY 가격 데이터의 날짜를 그대로 쓴다.
"""
from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ET = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")
OPEN = time(9, 30)
CLOSE = time(16, 0)


class TradingCalendar:
    def __init__(self, dates) -> None:
        idx = pd.DatetimeIndex(pd.to_datetime(list(dates))).normalize().unique().sort_values()
        if len(idx) == 0:
            raise ValueError("거래일 목록이 비어 있습니다. 가격 데이터를 먼저 받으세요.")
        self.index = idx
        self._set = set(idx)

    def is_trading_day(self, d) -> bool:
        return pd.Timestamp(d).normalize() in self._set

    def on_or_after(self, d) -> pd.Timestamp | None:
        i = self.index.searchsorted(pd.Timestamp(d).normalize(), side="left")
        return self.index[i] if i < len(self.index) else None

    def after(self, d) -> pd.Timestamp | None:
        i = self.index.searchsorted(pd.Timestamp(d).normalize(), side="right")
        return self.index[i] if i < len(self.index) else None

    def before(self, d) -> pd.Timestamp | None:
        i = self.index.searchsorted(pd.Timestamp(d).normalize(), side="left") - 1
        return self.index[i] if i >= 0 else None

    def position(self, d) -> int:
        """d가 거래일이면 그 위치, 아니면 -1."""
        ts = pd.Timestamp(d).normalize()
        i = self.index.searchsorted(ts, side="left")
        if i < len(self.index) and self.index[i] == ts:
            return int(i)
        return -1

    def last(self) -> pd.Timestamp:
        return self.index[-1]


def close_time_et(day: date) -> time:
    """NYSE 정기 조기 폐장일. 실제 개장 여부는 SPY 거래일 목록으로 별도 확인한다.

    https://www.nyse.com/trade/hours-calendars
    추수감사절 직후 금요일과 개장한 7월 3일·12월 24일에 적용한다.
    """
    thanksgiving_friday = day.month == 11 and day.weekday() == 4 and 23 <= day.day <= 29
    if thanksgiving_friday or (day.month, day.day) in {(7, 3), (12, 24)}:
        return time(13)
    return CLOSE


def session_from_time(t: time | None, day: date | None = None) -> str:
    if t is None:
        return "unknown"
    if t < OPEN:
        return "pre"
    if t < (close_time_et(day) if day else CLOSE):
        return "intraday"
    return "post"


def parse_time_et(s: str | None) -> time | None:
    if not s or not isinstance(s, str) or not s.strip():
        return None
    s = s.strip()
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).time()
        except ValueError:
            continue
    return None


def to_et(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(ET)


def align_t0(announced_date, session: str, cal: TradingCalendar) -> tuple[pd.Timestamp | None, dict]:
    """발표일(동부 기준)과 세션으로 T0를 정한다."""
    d = pd.Timestamp(announced_date).normalize()
    session = (session or "unknown").lower()
    flags = {"time_known": session != "unknown", "intraday": session == "intraday"}
    if not cal.is_trading_day(d):
        return cal.after(d), flags | {"non_trading_day": True}
    if session == "post":
        return cal.after(d), flags
    return d, flags


def align_t0_from_datetime(dt: datetime, cal: TradingCalendar) -> tuple[pd.Timestamp | None, dict]:
    et = to_et(dt)
    return align_t0(et.date(), session_from_time(et.time(), et.date()), cal)


def nan_if_none(x):
    return np.nan if x is None else x
