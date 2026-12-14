"""공개 질의만 사용한다. 기사 본문이나 사용자 프로필을 공급자에게 요청하지 않는다."""

import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urlunsplit
from xml.etree import ElementTree

import requests

from src.briefing import storage
from src.data import news

REPOS = {
    "LangGraph": "langchain-ai/langgraph",
    "Streamlit": "streamlit/streamlit",
    "Gemini": "googleapis/python-genai",
    "OpenAI": "openai/openai-python",
}
BLOG = "https://developers.googleblog.com/feeds/posts/default/"
QUERY = '("AI chips" OR "export controls" OR FOMC OR NVIDIA OR Tesla OR Microsoft OR "smart factory" OR robotics OR Gemini OR "digital twin") sourcelang:english'
INTERVAL = 600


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


def release(package):
    repo = REPOS[package]
    response = requests.get(f"https://api.github.com/repos/{repo}/releases/latest", timeout=8)
    response.raise_for_status()
    obj = response.json()
    if not obj["html_url"].startswith(f"https://github.com/{repo}/releases/"):
        raise ValueError("release URL")
    changes = [
        line.strip("* -")
        for line in (obj.get("body") or "").splitlines()
        if line.startswith(("* ", "- ")) and "release(" not in line.lower()
    ]
    important = [
        line for line in changes if re.search("deprecat|breaking|removed|sunset", line, re.IGNORECASE)
    ]
    excerpt = " / ".join((important or changes)[:2])[:380]
    return {
        "title": f"{package} {obj['tag_name']} release",
        "summary": excerpt,
        "published_at_utc": obj["published_at"],
        "provider": "github",
        "source": f"GitHub · {repo}",
        "url": obj["html_url"],
        "package": package,
        "tag": obj["tag_name"],
    }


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
    return {
        **{name: (lambda p=name: [release(p)]) for name in REPOS},
        "Google Developers": blog,
        "GDELT": gdelt,
    }


def refresh(manual=False, now=None):
    """공급자별 캐시. 수동 갱신도 최단 5분 간격으로 제한한다."""
    start = int(time.time() if now is None else now)

    def poll(entry):
        name, fetch = entry
        if not storage.reserve(name, start, INTERVAL // 2 if manual else INTERVAL):
            return False
        try:
            rows = fetch()
            collected = utc(time.time() if now is None else now)
            items = [
                dict(row, collected_at_utc=collected, published_at_utc=date_text(row.get("published_at_utc")))
                for row in rows
                if row.get("title") and safe_url(row.get("url"))
            ]
            storage.finish(name, start, f"성공 · {len(items)}건" if items else "0건 · 캐시 유지", items)
        except Exception as exc:  # noqa: BLE001 — 한 공급자의 오류는 나머지 수집과 분리
            code = getattr(getattr(exc, "response", None), "status_code", None)
            reason = f"HTTP {code}" if code else type(exc).__name__
            storage.finish(name, start, f"실패 · {reason} · 캐시 유지")
        return True

    with ThreadPoolExecutor(max_workers=6) as pool:
        return sum(pool.map(poll, sources().items()))


def articles(cache):
    items = [it for feed in cache.values() for it in feed["items"]]
    ordered = sorted(items, key=lambda it: it.get("provider") == "gdelt")
    unique = {}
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
            unique.setdefault(key, item)
    return news.dedup(list(unique.values()))
