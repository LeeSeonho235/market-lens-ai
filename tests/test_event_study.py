import numpy as np
import pandas as pd
import pytest

import config
from src.analysis.event_study import (LABEL_LOW, LABEL_MID, LABEL_REF, aggregate, confidence_label,
                                      daily_returns, window_stats)
from src.data.calendar import TradingCalendar
from src.data.prices import split_continuity_issues


def make_wide(jump_day=30, jump=0.05, n=80):
    dates = pd.bdate_range("2024-01-01", periods=n)
    rng = np.random.default_rng(0)
    mkt = rng.normal(0, 0.01, n)
    spy = 100 * np.cumprod(1 + mkt)
    stock_r = mkt.copy()
    stock_r[jump_day] += jump  # T0에만 +5% 초과수익
    stock = 50 * np.cumprod(1 + stock_r)
    return pd.DataFrame({"SPY": spy, "NVDA": stock}, index=dates), dates


def test_car_jump_only_on_t0():
    wide, dates = make_wide()
    cal = TradingCalendar(dates)
    st = window_stats(wide, daily_returns(wide), "NVDA", dates[30], cal)
    assert st["car1"] == pytest.approx(0.05, abs=1e-9)
    assert st["car5"] == pytest.approx(0.05, abs=1e-9)
    assert st["car20"] == pytest.approx(0.05, abs=1e-9)
    assert st["pre5"] == pytest.approx(0.0, abs=1e-9)
    import json
    path = json.loads(st["path_json"])
    assert path[config.PATH_PRE - 1] == pytest.approx(0.0)        # T0-1 = 0
    assert path[config.PATH_PRE] == pytest.approx(0.05, abs=1e-9)  # T0


def test_incomplete_window_is_nan():
    wide, dates = make_wide(jump_day=75)
    cal = TradingCalendar(dates)
    st = window_stats(wide, daily_returns(wide), "NVDA", dates[75], cal)
    assert not np.isnan(st["car5"])
    assert np.isnan(st["car20"])


def test_aggregate_and_labels():
    a = aggregate([0.01, -0.02, np.nan, 0.03])
    assert a["n"] == 3 and a["up"] == 2 and a["down"] == 1
    assert confidence_label(a) == LABEL_REF  # n<5
    a = aggregate([0.01] * 6 + [-0.01] * 2)
    assert confidence_label(a) == LABEL_LOW   # n<15
    a = aggregate([0.02 + 0.001 * i for i in range(16)] + [-0.001] * 2)
    assert confidence_label(a) == LABEL_MID


def test_split_continuity_detects_unadjusted():
    dates = pd.bdate_range("2024-06-03", periods=10)
    px = pd.DataFrame({"NVDA": [1200.0] * 5 + [120.0] * 5}, index=dates)  # 10:1 분할 미반영
    assert split_continuity_issues(px)
    adj = pd.DataFrame({"NVDA": [120.0] * 10}, index=dates)
    assert not split_continuity_issues(adj)
