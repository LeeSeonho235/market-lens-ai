"""Alpha Vantage: 실적 EPS(예상/발표/서프라이즈)와 최근 뉴스.

무료 키는 하루 25회·분당 5회. 그래서
- EARNINGS 는 종목당 1회(총 5회)만 받고 data/raw/에 저장한다.
- 한도 초과 응답({"Information": ...} / {"Note": ...})은 저장하지 않고 오류로 알린다.
"""
from __future__ import annotations

import logging
import time

import pandas as pd

import config
from src.data.http import FetchError, cached_json, get

log = logging.getLogger(__name__)
URL = "https://www.alphavantage.co/query"


def _call(params: dict) -> dict:
    if not config.ALPHAVANTAGE_API_KEY:
        raise FetchError(".env에 ALPHAVANTAGE_API_KEY를 넣으세요.")
    time.sleep(13)  # 분당 5회 제한
    data = get(URL, params=params | {"apikey": config.ALPHAVANTAGE_API_KEY}).json()
    for k in ("Information", "Note", "Error Message"):
        if k in data:
            raise FetchError(f"Alpha Vantage: {data[k]}")
    return data


def earnings(ticker: str, refresh: bool = False) -> pd.DataFrame:
    data = cached_json(f"av_earnings_{ticker}.json",
                       lambda: _call({"function": "EARNINGS", "symbol": ticker}), refresh=refresh)
    q = pd.DataFrame(data.get("quarterlyEarnings", []))
    if q.empty:
        return q
    for c in ("reportedEPS", "estimatedEPS", "surprise", "surprisePercentage"):
        if c in q.columns:
            q[c] = pd.to_numeric(q[c], errors="coerce")
    q["ticker"] = ticker
    return q


def news_sentiment(ticker: str, time_from: str, limit: int = 50) -> list[dict]:
    """time_from: YYYYMMDDTHHMM. 호출 1회를 쓴다(캐시하지 않음 → 호출 측에서 news 테이블에 저장)."""
    data = _call({"function": "NEWS_SENTIMENT", "tickers": ticker,
                  "time_from": time_from, "limit": str(limit), "sort": "LATEST"})
    out = []
    for it in data.get("feed", []):
        out.append({
            "title": it.get("title", ""),
            "url": it.get("url", ""),
            "summary": it.get("summary", ""),
            "source": it.get("source", ""),
            "published_at_utc": pd.to_datetime(it.get("time_published"), format="%Y%m%dT%H%M%S",
                                               errors="coerce").strftime("%Y-%m-%dT%H:%M:%SZ"),
            "provider": "alphavantage",
        })
    return out
