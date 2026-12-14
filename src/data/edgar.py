"""SEC EDGAR에서 실적 발표(8-K Item 2.02) 시각을 가져온다.

- https://data.sec.gov/submissions/CIK##########.json
- 헤더 User-Agent 필수(.env의 SEC_USER_AGENT), 초당 10회 이하
- acceptanceDateTime 은 끝에 'Z'가 붙어 있지만 실제로는 미국 동부 시각으로 기록된다
  (예: 장 마감 후 실적 발표가 16:2x 로 찍힘). 그래서 동부 시각으로 해석한다.
"""
from __future__ import annotations

import logging
import time

import pandas as pd

import config
from src.data.http import FetchError, cached_json, get

log = logging.getLogger(__name__)
BASE = "https://data.sec.gov/submissions/"


def _headers() -> dict:
    if not config.SEC_USER_AGENT:
        raise FetchError(".env에 SEC_USER_AGENT(예: 'MarketLensAI 이름 email@example.com')를 넣으세요.")
    return {"User-Agent": config.SEC_USER_AGENT, "Accept-Encoding": "gzip, deflate"}


def _fetch(name: str, refresh: bool = False) -> dict:
    def go():
        time.sleep(0.15)
        return get(BASE + name, headers=_headers()).json()
    return cached_json(f"edgar_{name}", go, refresh=refresh)


def _frame(block: dict) -> pd.DataFrame:
    keys = ["accessionNumber", "filingDate", "acceptanceDateTime", "form", "items", "primaryDocument"]
    return pd.DataFrame({k: block.get(k, []) for k in keys})


def earnings_filings(ticker: str, refresh: bool = False) -> pd.DataFrame:
    cik = config.SEC_CIKS[ticker]
    main = _fetch(f"CIK{cik}.json", refresh=refresh)
    frames = [_frame(main["filings"]["recent"])]
    for f in main["filings"].get("files", []):
        try:
            frames.append(_frame(_fetch(f["name"], refresh=refresh)))
        except FetchError as e:
            log.warning("EDGAR 추가 파일 실패 %s: %s", f.get("name"), e)
    df = pd.concat(frames, ignore_index=True)
    df = df[(df["form"] == "8-K") & df["items"].fillna("").str.contains("2.02", regex=False)].copy()
    # 'Z'가 붙어 있어도 동부 시각으로 해석한다. 다만 5종목은 모두 장 마감 후(16시대) 실적을 내므로,
    # 시각 중앙값이 19시 이후면 실제 UTC로 기록된 것으로 보고 동부 시각으로 변환한다(자동 점검).
    ts = pd.to_datetime(df["acceptanceDateTime"].str.replace("Z", "", regex=False).str[:19],
                        errors="coerce")
    if len(ts.dropna()) and ts.dropna().dt.hour.median() >= 19:
        log.warning("EDGAR %s: acceptanceDateTime이 UTC로 보입니다 → 동부 시각으로 변환", ticker)
        ts = ts.dt.tz_localize("UTC").dt.tz_convert("America/New_York").dt.tz_localize(None)
    df["announced_date"] = ts.dt.strftime("%Y-%m-%d")
    df["announced_time_et"] = ts.dt.strftime("%H:%M")
    df["ticker"] = ticker
    cik_int = str(int(cik))
    df["source_url"] = [
        f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{a.replace('-', '')}/{d}"
        for a, d in zip(df["accessionNumber"], df["primaryDocument"].fillna(""))
    ]
    df = df[df["announced_date"] >= config.EVENT_START]
    return df[["ticker", "announced_date", "announced_time_et", "accessionNumber", "source_url"]] \
        .drop_duplicates("announced_date").sort_values("announced_date").reset_index(drop=True)
