"""최근 뉴스 수집(GDELT DOC 2.0, Alpha Vantage)과 중복 제거.

- 기사 본문은 수집·저장하지 않는다. 제목, 요약(있을 때), URL, 매체, 발행 시각만.
- GDELT DOC API는 최근 약 3개월만 검색되고, 요청 간격은 5초 이상 둔다.
"""

from __future__ import annotations

import logging
import re
import time

import pandas as pd

import config
from src import db
from src.analysis.textsim import cosine, text_vector
from src.data import alphavantage
from src.data.http import get, short_hash

log = logging.getLogger(__name__)
GDELT = "https://api.gdeltproject.org/api/v2/doc/doc"

DEFAULT_QUERIES = {
    "NVDA": '(nvidia OR "export controls" OR "AI chips") sourcelang:english',
    "AMD": '("advanced micro devices" OR "AMD chips") sourcelang:english',
    "AAPL": '(apple iphone OR "apple earnings") sourcelang:english',
    "MSFT": '(microsoft azure OR "microsoft earnings") sourcelang:english',
    "TSLA": '(tesla OR "tesla earnings") sourcelang:english',
    "_FOMC": '("federal reserve" OR fomc) "interest rate" sourcelang:english',
}


def fetch_gdelt(query: str, timespan: str = "7d", max_records: int = 75) -> list[dict]:
    time.sleep(5.5)
    r = get(
        GDELT,
        timeout=8,
        retries=1,
        params={
            "query": query,
            "mode": "artlist",
            "format": "json",
            "maxrecords": str(max_records),
            "timespan": timespan,
            "sort": "DateDesc",
        },
    )
    try:
        arts = r.json()["articles"]
        if not isinstance(arts, list):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise ValueError("GDELT 기사 목록 형식 오류") from None
    out = []
    for a in arts:
        seen = pd.to_datetime(
            a.get("seendate"), format="%Y%m%dT%H%M%SZ", errors="coerce"
        )
        out.append(
            {
                "title": a.get("title", "").strip(),
                "url": a.get("url", ""),
                "summary": "",
                "source": a.get("domain", ""),
                "published_at_utc": seen.strftime("%Y-%m-%dT%H:%M:%SZ")
                if pd.notna(seen)
                else "",
                "provider": "gdelt",
            }
        )
    return out


def _norm_title(t: str) -> str:
    t = t.lower()
    t = re.sub(r"[^0-9a-z가-힣 ]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def identity(item):
    title = item["title"]
    # 비교 부호와 발표일이 다른 공지는 같은 사건으로 합치지 않는다.
    return "|".join(
        [
            _norm_title(title),
            "".join(re.findall(r"!=|[<>=~]+", title)),
            (item.get("published_at_utc") or item.get("seen_at_utc") or "")[:10],
        ]
    )


def dedup(items: list[dict], threshold: float = 0.88) -> list[dict]:
    """같은 날짜의 유사 기사 출처를 대표에 남긴다. 버전과 방향이 다르면 분리한다."""
    reps, vecs, guards = [], [], []
    for it in sorted(items, key=lambda x: x.get("published_at_utc") or "9999"):
        title = it["title"]
        key = identity(it)
        v = text_vector(_norm_title(title))
        guard = (
            key.split("|")[1:],
            re.findall(
                r"\d+(?:\.\d+)*|강화|완화|이하|미만|초과|이상|인하|인상|tighten|ease|cut|rais|before|after|above|below",
                title.lower(),
            ),
        )
        for i, rv in enumerate(vecs):
            if guard == guards[i] and cosine(v, rv) >= threshold:
                reps[i]["coverage"].append(
                    {k: it.get(k, "") for k in ("title", "source", "url")}
                )
                break
        else:
            reps.append(
                dict(
                    it,
                    dedup_group=short_hash(key),
                    coverage=list(it.get("coverage", [])),
                )
            )
            vecs.append(v)
            guards.append(guard)
    return reps


def tag_tickers(text: str) -> list[str]:
    low = text.lower()
    return [t for t, al in config.TICKER_ALIASES.items() if any(a in low for a in al)]


def save_news(items: list[dict]) -> int:
    db.init_db()
    n = 0
    with db.connect() as con:
        for it in items:
            nid = short_hash(it["url"] or it["title"])
            tickers = ",".join(tag_tickers(it["title"] + " " + it.get("summary", "")))
            cur = con.execute(
                "INSERT OR IGNORE INTO news VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    nid,
                    it.get("published_at_utc", ""),
                    it.get("source", ""),
                    it["title"],
                    it["url"],
                    it.get("summary", ""),
                    tickers,
                    it.get("provider", ""),
                    it.get("dedup_group", ""),
                ),
            )
            n += cur.rowcount
    return n


def refresh_recent_news(ticker: str, use_av: bool = True) -> int:
    items = []
    try:
        items += fetch_gdelt(DEFAULT_QUERIES.get(ticker, ticker))
    except Exception as e:
        log.warning("GDELT 실패: %s", type(e).__name__)
    if use_av and config.ALPHAVANTAGE_API_KEY:
        try:
            frm = (pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=7)).strftime(
                "%Y%m%dT%H%M"
            )
            items += alphavantage.news_sentiment(ticker, frm)
        except Exception as e:
            log.warning("Alpha Vantage 뉴스 실패: %s", type(e).__name__)
    return save_news(dedup([i for i in items if i["title"]]))


def load_recent_news(ticker: str | None = None, limit: int = 60) -> pd.DataFrame:
    if not db.db_exists():
        return pd.DataFrame()
    df = db.read_df(
        "SELECT * FROM news ORDER BY published_at_utc DESC LIMIT ?", (limit * 3,)
    )
    if ticker:
        df = df[
            df["tickers"].fillna("").str.contains(ticker)
            | (df["tickers"].fillna("") == "")
        ]
    return df.head(limit)
