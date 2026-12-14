from datetime import datetime

import pandas as pd

from src.data.calendar import ET, TradingCalendar, align_t0, align_t0_from_datetime, session_from_time


def cal():
    # 2025-04-14(월) ~ 2025-04-25(금), 2025-04-18(금) 성금요일 휴장
    days = pd.bdate_range("2025-04-14", "2025-04-25")
    days = [d for d in days if d != pd.Timestamp("2025-04-18")]
    return TradingCalendar(days)


def test_post_close_goes_next_day():
    t0, f = align_t0_from_datetime(datetime(2025, 4, 15, 16, 10, tzinfo=ET), cal())
    assert t0 == pd.Timestamp("2025-04-16")
    assert f["time_known"]


def test_premarket_same_day():
    t0, _ = align_t0_from_datetime(datetime(2025, 4, 15, 8, 0, tzinfo=ET), cal())
    assert t0 == pd.Timestamp("2025-04-15")


def test_intraday_same_day_flag():
    t0, f = align_t0("2025-04-15", "intraday", cal())
    assert t0 == pd.Timestamp("2025-04-15") and f["intraday"]


def test_post_close_before_holiday_skips_holiday():
    # 목요일 장 마감 후 → 금요일 휴장 → 다음 월요일
    t0, _ = align_t0("2025-04-17", "post", cal())
    assert t0 == pd.Timestamp("2025-04-21")


def test_unknown_time_on_weekend_goes_next_trading_day():
    t0, f = align_t0("2025-04-19", "unknown", cal())  # 토요일
    assert t0 == pd.Timestamp("2025-04-21")
    assert not f["time_known"]


def test_utc_input_converted_to_et():
    # 2025-04-15 20:10 UTC = 16:10 EDT → 장 마감 후
    from datetime import timezone
    t0, _ = align_t0_from_datetime(datetime(2025, 4, 15, 20, 10, tzinfo=timezone.utc), cal())
    assert t0 == pd.Timestamp("2025-04-16")


def test_session_boundaries():
    from datetime import time
    assert session_from_time(time(9, 29)) == "pre"
    assert session_from_time(time(9, 30)) == "intraday"
    assert session_from_time(time(16, 0)) == "post"
    assert session_from_time(None) == "unknown"
