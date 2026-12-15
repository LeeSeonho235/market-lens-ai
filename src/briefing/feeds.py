"""공개 질의만 사용한다. 기사 본문이나 사용자 프로필을 공급자에게 요청하지 않는다."""

import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from threading import Lock
from urllib.parse import urlsplit, urlunsplit
from xml.etree import ElementTree

import requests

from src.briefing import storage
from src.data import news

BLOG = "https://developers.googleblog.com/feeds/posts/default/"
QUERY = (
    '("AI chips" OR "export controls" OR FOMC OR NVIDIA OR Tesla OR Microsoft OR '
    'robotics OR "quantum computing" OR "cyber attack" OR "food recall" OR '
    '"wheat prices" OR "data centers" OR "electric vehicles") sourcelang:english'
)
INTERVAL = 600
_REFRESH_LOCK = Lock()


def safe_url(url):
    try:
        parts = urlsplit(url)
        return bool(
            parts.scheme in ("http", "https")
            and parts.hostname
            and not parts.username
            and not any(c.isspace() or c == chr(92) for c in url)
        )
    except (TypeError, ValueError):
        return False


def utc(timestamp):
    return datetime.fromtimestamp(timestamp, UTC).isoformat(timespec="seconds")


def date_text(raw):
    if not raw:
        return ""
    try:
        try:
            value = datetime.fromisoformat(raw)
        except ValueError:
            value = parsedate_to_datetime(raw)
        return utc(value.timestamp()) if value.tzinfo else ""
    except (ValueError, TypeError, OverflowError, OSError):
        return ""


def parse_feed(content):
    if len(content) > 1_000_000 or b"<!DOCTYPE" in content.upper() or b"\x00" in content:
        raise ValueError("RSS 형식 오류")
    root = ElementTree.fromstring(content)
    rows = []
    for entry in (root.findall(".//item") or root.findall("{*}entry"))[:50]:
        link = entry.find("{*}link")
        url = (link.get("href") or link.text or "").strip() if link is not None else ""
        if not safe_url(url) or urlsplit(url).hostname != "developers.googleblog.com":
            continue
        title = (entry.findtext("{*}title") or "").strip()
        stamp = entry.findtext("{*}pubDate") or entry.findtext("{*}published")
        if title:
            rows.append(
                {
                    "title": title[:350],
                    "url": url,
                    "source": "Google Developers",
                    "provider": "google",
                    "published_at_utc": date_text(stamp),
                    "summary": "",
                }
            )
    if not rows:
        raise ValueError("공식 공지 없음")
    return rows


def blog():
    with requests.get(BLOG, timeout=8, stream=True) as response:
        response.raise_for_status()
        content = bytearray()
        for chunk in response.iter_content(16384):
            content.extend(chunk)
            if len(content) > 1_000_000:
                raise ValueError("RSS 크기 초과")
    return parse_feed(bytes(content))


def gdelt():
    rows = news.fetch_gdelt(QUERY, timespan="1d", max_records=75)
    return [dict(row, seen_at_utc=row.get("published_at_utc"), published_at_utc="") for row in rows]


def sources():
    # 수집기와 원문 검증만 공유한다. Telegram 설정 및 Actions 이력은 사용하지 않는다.
    from src.alerts.sources import RSS, ORIGINS, _rss, is_live

    def official(provider):
        rows = [item for item in _rss(provider) if is_live(item)]
        if not rows:
            raise ValueError("유효한 공식 기사 없음")
        return rows

    return {
        **{ORIGINS[p][0]: (lambda p=p: official(p)) for p in RSS},
        "Google Developers": blog,
        "GDELT": gdelt,
    }


def article_time(item):
    """원문 발행 시각 우선. GDELT의 발견 시각은 발행 시각으로 저장하지 않는다."""
    stamp = item.get("published_at_utc") or item.get("seen_at_utc")
    value = date_text(stamp)
    return int(datetime.fromisoformat(value).timestamp()) if value else None


def _retain_recent(latest, previous, now):
    # 공급자 페이지에서 밀려난 기사도 두 구간 비교가 끝날 때까지 보관한다.
    urls = {item["url"] for item in latest}
    return latest + [
        item for item in previous
        if item.get("url") not in urls and (stamp := article_time(item)) is not None
        and now - 7200 < stamp <= now
    ]


def refresh(manual=False, now=None):
    """동시에 진입한 세션은 진행 중인 수집 결과를 기다린 뒤 같은 캐시를 읽는다."""
    with _REFRESH_LOCK:
        return _refresh(manual, now)


def _refresh(manual, now):
    # 다른 프로세스의 동시 요청은 SQLite의 provider별 원자적 예약으로 차단한다.
    start = int(time.time() if now is None else now)
    previous = storage.feeds()
    interval = INTERVAL // 2 if manual else INTERVAL
    due = [
        (name, fetch) for name, fetch in sources().items()
        if name not in previous or start - previous[name]["attempted"] >= interval
    ]
    if not due:
        return 0

    def poll(entry):
        name, fetch = entry
        if not storage.reserve(name, start, interval):
            return False
        try:
            rows = fetch()
            collected = utc(time.time() if now is None else now)
            items = [
                dict(row, collected_at_utc=collected, published_at_utc=date_text(row.get("published_at_utc")))
                for row in rows
                if row.get("title") and safe_url(row.get("url"))
            ]
            status = f"성공 · {len(items)}건" if items else "0건 · 캐시 유지"
            if items:
                items = _retain_recent(items, previous.get(name, {}).get("items", []), start)
            storage.finish(name, start, status, items)
        except Exception as exc:  # noqa: BLE001 — 한 공급자의 오류는 나머지 수집과 분리
            code = getattr(getattr(exc, "response", None), "status_code", None)
            reason = f"HTTP {code}" if code else type(exc).__name__
            storage.finish(name, start, f"실패 · {reason} · 캐시 유지")
        return True

    with ThreadPoolExecutor(max_workers=6) as pool:
        return sum(pool.map(poll, due))


def active_cache():
    """지원 중단된 피드의 기록은 DB에 남기되 이번 수집 결과에 합산하지 않는다."""
    active = sources()
    return {name: row for name, row in storage.feeds().items() if name in active}


def articles(cache):
    items = [
        it for feed in cache.values() for it in feed["items"]
        if it.get("provider") not in ("example", "scenario", "github")
        and not any(k in it for k in ("scenario", "demo", "example", "synthetic"))
    ]
    ordered = sorted(items, key=lambda it: it.get("provider") == "gdelt")
    result, urls, titles = [], set(), set()
    for item in ordered:
        if safe_url(item.get("url")):
            url = urlsplit(item["url"])
            key = urlunsplit(
                (
                    url.scheme,
                    url.netloc.lower(),
                    url.path.rstrip("/"),
                    re.sub(r"(^|&)utm_[^&]+", "", url.query).strip("&"),
                    "",
                )
            )
            # 같은 발행처의 동일 제목만 미리 접는다. 타사 보도와 유사 제목은
            # 회사·발표 방향을 보는 공통 사건 분류와 교차 확인 단계에 넘긴다.
            identity = (item.get("publisher") or item.get("source"), news.identity(item))
            if key not in urls and identity not in titles:
                result.append(item)
                urls.add(key)
                titles.add(identity)
    return result
