"""가격 데이터: yfinance로 한 번 받아 CSV로 고정하고, 이후에는 파일만 읽는다.

- auto_adjust=True (분할·배당 반영 수정주가)
- yfinance가 막히면(429 등) Tiingo(키 필요) → Stooq 순서로 대체
- 받은 뒤 분할일 연속성 검사(일간 ±40% 초과 없는지)
"""
from __future__ import annotations

import io
import logging

import numpy as np
import pandas as pd

import config
from src.data.http import FetchError, get

log = logging.getLogger(__name__)

ALL_SYMBOLS = config.TICKERS + config.BENCHMARKS

# 테스트로 확인할 주식분할일
KNOWN_SPLITS = [
    ("NVDA", "2021-07-20"),
    ("NVDA", "2024-06-10"),
    ("TSLA", "2020-08-31"),
    ("TSLA", "2022-08-25"),
    ("AAPL", "2020-08-31"),
]


def _from_yfinance(symbols: list[str], start: str) -> pd.DataFrame:
    import yfinance as yf

    df = yf.download(symbols, start=start, auto_adjust=True, progress=False,
                     group_by="ticker", threads=False)
    if df is None or df.empty:
        raise FetchError("yfinance가 빈 데이터를 반환했습니다(요청 제한일 수 있음).")
    rows = []
    for s in symbols:
        if s not in df.columns.get_level_values(0):
            log.warning("yfinance: %s 없음", s)
            continue
        sub = df[s].dropna(subset=["Close"])
        rows.append(pd.DataFrame({
            "ticker": s,
            "date": sub.index.strftime("%Y-%m-%d"),
            "adj_close": sub["Close"].astype(float).values,
            "close": sub["Close"].astype(float).values,
            "volume": sub["Volume"].astype(float).values,
        }))
    if not rows:
        raise FetchError("yfinance에서 받은 종목이 없습니다.")
    return pd.concat(rows, ignore_index=True)


def _from_tiingo(symbols: list[str], start: str) -> pd.DataFrame:
    if not config.TIINGO_API_KEY:
        raise FetchError("TIINGO_API_KEY가 없습니다.")
    rows = []
    for s in symbols:
        r = get(f"https://api.tiingo.com/tiingo/daily/{s.lower()}/prices",
                params={"startDate": start, "token": config.TIINGO_API_KEY, "format": "json"})
        data = r.json()
        sub = pd.DataFrame(data)
        rows.append(pd.DataFrame({
            "ticker": s,
            "date": pd.to_datetime(sub["date"]).dt.strftime("%Y-%m-%d"),
            "adj_close": sub["adjClose"].astype(float),
            "close": sub["close"].astype(float),
            "volume": sub["volume"].astype(float),
        }))
    return pd.concat(rows, ignore_index=True)


def _from_stooq(symbols: list[str], start: str) -> pd.DataFrame:
    rows = []
    for s in symbols:
        r = get("https://stooq.com/q/d/l/", params={"s": f"{s.lower()}.us", "i": "d"})
        sub = pd.read_csv(io.StringIO(r.text))
        if "Close" not in sub.columns:
            raise FetchError(f"Stooq 응답 형식이 다릅니다: {s}")
        sub = sub[sub["Date"] >= start]
        rows.append(pd.DataFrame({
            "ticker": s, "date": sub["Date"], "adj_close": sub["Close"].astype(float),
            "close": sub["Close"].astype(float), "volume": sub.get("Volume", np.nan),
        }))
    return pd.concat(rows, ignore_index=True)


def download_prices(symbols: list[str] | None = None, start: str | None = None) -> pd.DataFrame:
    symbols = symbols or ALL_SYMBOLS
    start = start or config.PRICE_START
    errors = []
    for name, fn in (("yfinance", _from_yfinance), ("tiingo", _from_tiingo), ("stooq", _from_stooq)):
        try:
            df = fn(symbols, start)
            log.info("가격 데이터 수집 완료: %s (%d행)", name, len(df))
            df["source"] = name
            return df
        except Exception as e:  # 다음 공급자로
            errors.append(f"{name}: {e}")
            log.warning("가격 수집 실패 %s: %s", name, e)
    raise FetchError("모든 가격 공급자 실패\n" + "\n".join(errors))


def save_prices(df: pd.DataFrame) -> None:
    config.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    df.sort_values(["ticker", "date"]).to_csv(config.PRICES_CSV, index=False)


def load_prices_long() -> pd.DataFrame:
    if not config.PRICES_CSV.exists():
        raise FileNotFoundError(
            f"{config.PRICES_CSV} 가 없습니다. `python scripts/build_all.py` 를 먼저 실행하세요.")
    return pd.read_csv(config.PRICES_CSV, dtype={"ticker": str, "date": str})


def to_wide(long_df: pd.DataFrame) -> pd.DataFrame:
    wide = long_df.pivot_table(index="date", columns="ticker", values="adj_close", aggfunc="last")
    wide.index = pd.to_datetime(wide.index)
    return wide.sort_index()


def update_prices_incremental() -> int:
    """마지막 날짜 이후만 받아 붙인다. 추가된 행 수를 돌려준다."""
    old = load_prices_long()
    last = pd.to_datetime(old["date"]).max()
    start = (last + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    try:
        new = download_prices(start=start)
    except FetchError as e:
        log.warning("증분 업데이트 실패: %s", e)
        return 0
    new = new[new["date"] > last.strftime("%Y-%m-%d")]
    if new.empty:
        return 0
    merged = pd.concat([old, new], ignore_index=True).drop_duplicates(["ticker", "date"], keep="last")
    save_prices(merged)
    return len(new)


def split_continuity_issues(wide: pd.DataFrame, max_abs: float = 0.40) -> list[str]:
    """일간수익률 절대값이 max_abs를 넘는 날을 찾는다(수정주가가 아니면 분할일에 걸림)."""
    rets = wide.pct_change(fill_method=None)
    issues = []
    for col in rets.columns:
        bad = rets[col][rets[col].abs() > max_abs]
        for d, v in bad.items():
            issues.append(f"{col} {d.date()} {v:+.1%}")
    return issues
