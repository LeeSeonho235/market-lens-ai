"""개발·테스트용 합성 데이터. **실제 시장 데이터가 아니다.**

네트워크 없이 파이프라인·화면·에이전트 루프를 끝까지 돌려 보기 위한 용도다.
DATA_MODE=synthetic 일 때만 쓰이고, 화면에 빨간 경고 배너가 뜬다.
수출 규제 사건 날짜는 실제 CSV를 쓰지만, 주가 반응은 난수로 만든 값이다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import config


def make_prices(start: str = config.PRICE_START, end: str = "2026-12-16", seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start, end)
    n = len(dates)
    mkt = rng.normal(0.0004, 0.011, n)
    rows = []
    betas = {"SPY": 1.0, "QQQ": 1.15, "SOXX": 1.4, "NVDA": 1.8, "AMD": 1.7, "TSLA": 1.9,
             "AAPL": 1.1, "MSFT": 1.05}
    for t in config.TICKERS + config.BENCHMARKS:
        b = betas[t]
        idio = 0 if t == "SPY" else rng.normal(0.0002, 0.012 * (b / 1.2), n)
        r = b * mkt + idio
        px = 100 * np.exp(np.cumsum(np.log1p(r)))
        rows.append(pd.DataFrame({"ticker": t, "date": dates.strftime("%Y-%m-%d"),
                                  "adj_close": px, "close": px, "volume": 1e6}))
    return pd.concat(rows, ignore_index=True)


def make_earnings(cal_dates: pd.DatetimeIndex, seed: int = 11) -> tuple[pd.DataFrame, pd.DataFrame]:
    """EDGAR filings·AV earnings와 같은 모양의 합성 표."""
    rng = np.random.default_rng(seed)
    filings, av = [], []
    for i, t in enumerate(config.TICKERS):
        months = pd.date_range("2016-01-20", "2026-11-30", freq="3MS") + pd.Timedelta(days=20 + i * 3)
        for m in months:
            d = pd.Timestamp(m)
            while d.weekday() >= 5:
                d += pd.Timedelta(days=1)
            ds = d.strftime("%Y-%m-%d")
            filings.append({"ticker": t, "announced_date": ds, "announced_time_et": "16:10",
                            "accessionNumber": f"SYN-{t}-{ds}",
                            "source_url": "https://example.invalid/synthetic"})
            sp = float(np.round(rng.normal(4, 8), 2))
            av.append({"ticker": t, "reportedDate": ds, "surprisePercentage": sp,
                       "reportedEPS": 1.0, "estimatedEPS": 1.0, "fiscalDateEnding": ds})
    return pd.DataFrame(filings), pd.DataFrame(av)


def make_fomc() -> pd.DataFrame:
    rows = []
    rate = 0.5
    plan = [("2016-12-14", "hike"), ("2017-03-15", "hike"), ("2017-06-14", "hike"),
            ("2017-12-13", "hike"), ("2018-03-21", "hike"), ("2018-06-13", "hike"),
            ("2018-09-26", "hike"), ("2018-12-19", "hike"), ("2019-07-31", "cut"),
            ("2019-09-18", "cut"), ("2019-10-30", "cut"), ("2020-03-03", "cut"),
            ("2022-03-16", "hike"), ("2022-05-04", "hike"), ("2022-06-15", "hike"),
            ("2022-07-27", "hike"), ("2022-09-21", "hike"), ("2022-11-02", "hike"),
            ("2022-12-14", "hike"), ("2023-02-01", "hike"), ("2023-03-22", "hike"),
            ("2023-05-03", "hike"), ("2023-07-26", "hike"), ("2024-09-18", "cut"),
            ("2024-11-07", "cut"), ("2024-12-18", "cut"), ("2025-09-17", "cut"),
            ("2025-10-29", "cut"), ("2025-12-10", "cut"), ("2026-12-10", "hike")]
    prev_dir, prev_d = None, None
    for d, a in plan:
        size = 50 if d in ("2020-03-03", "2024-09-18", "2022-05-04") else 25
        if d in ("2022-06-15", "2022-07-27", "2022-09-21", "2022-11-02"):
            size = 75
        before = rate
        rate = rate + size / 100 if a == "hike" else rate - size / 100
        gap = (pd.Timestamp(d) - pd.Timestamp(prev_d)).days if prev_d else 9999
        rows.append({"announced_date": d, "announced_time_et": "14:00", "session": "intraday",
                     "action": a, "size_bp": size,
                     "cycle_position": "first" if (gap > 180 or prev_dir != a) else "continuation",
                     "rate_after": round(rate, 2), "rate_before": round(before, 2)})
        prev_dir, prev_d = a, d
    return pd.DataFrame(rows)


def make_context(dates: pd.DatetimeIndex, seed: int = 5) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    n = len(dates)
    vix = np.clip(18 + np.cumsum(rng.normal(0, 0.6, n)) * 0.1, 10, 60)
    return pd.DataFrame({"DFF": np.linspace(0.4, 4.1, n), "DGS10": np.linspace(2.0, 4.3, n),
                         "VIXCLS": vix}, index=dates)
