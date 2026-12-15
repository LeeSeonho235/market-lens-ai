"""고정 공개 피드 전용 수집기. 관심 목록, ZIP, 앱 DB와 사용자 입력을 읽지 않는다."""

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from html import unescape
from urllib.parse import parse_qsl, unquote, urlsplit
from xml.etree import ElementTree

import requests

import config
from src import scenarios
from src.briefing import feeds, pipeline
from src.data import edgar

AGENT = "MarketLensAI/2.2 (+https://github.com/LeeSeonho235/market-lens-ai)"
REPOS = {**feeds.REPOS, "Pandas": "pandas-dev/pandas"}
RSS = {
    "fed": "https://www.federalreserve.gov/feeds/press_monetary.xml",
    "bis": "https://www.federalregister.gov/api/v1/documents.rss?conditions%5Bagencies%5D%5B%5D=industry-and-security-bureau",
    "amd": "https://ir.amd.com/news-events/press-releases/rss",
    "nvda": "https://nvidianews.nvidia.com/rss.xml",
    "sky": "https://feeds.skynews.com/feeds/rss/business.xml",
    "google": "https://blog.google/rss/",
    "python": "https://blog.python.org/rss.xml",
    "openai_status": "https://status.openai.com/feed.rss",
}
# 출처 표시, 동일 발행처 식별자, 원문 링크 허용 범위
ORIGINS = {
    "fed": (
        "Federal Reserve",
        "federalreserve.gov",
        "www.federalreserve.gov/newsevents/pressreleases/",
    ),
    "bis": (
        "Federal Register · BIS",
        "federalregister.gov",
        "www.federalregister.gov/documents/",
    ),
    "amd": ("AMD IR", "amd.com", "ir.amd.com/news-events/press-releases/detail/"),
    "nvda": (
        "NVIDIA Newsroom",
        "nvidia.com",
        ("nvidianews.nvidia.com/news/", "blogs.nvidia.com/blog/"),
    ),
    "sky": ("Sky News Business", "sky.com", "news.sky.com/story/"),
    "google": ("Google Blog", "google.com", "blog.google/"),
    "python": ("Python Insider", "python.org", "blog.python.org/"),
    "openai_status": ("OpenAI Status", "openai", "status.openai.com/incidents/"),
    "ghsa": ("GitHub Advisory Database", "github", "github.com/advisories/GHSA-"),
}


# EDGAR는 공시 배포처다. 회사 공지와 같은 자료를 독립 보도로 중복 가산하지 않는다.
ISSUERS = {
    str(int(cik)): config.COMPANY_NAMES[t].lower() + ".com"
    for t, cik in config.SEC_CIKS.items()
}
# 데모가 실제 피드로 잘못 표시되더라도 제목으로 한 번 더 차단한다.
DEMO_TITLES = {row["title"].strip().casefold() for row in pipeline.examples()} | {
    row["title"].strip().casefold()
    for scenario in scenarios.load()
    for row in scenario.get("news", [])
}


def _origin(provider, url, package):
    if provider == "sec":
        cik = urlsplit(url).path.split("/")[4]
        return "SEC EDGAR", ISSUERS[cik], f"www.sec.gov/Archives/edgar/data/{cik}/"
    if provider != "github":
        return ORIGINS[provider]
    repo = REPOS[package]
    owner = repo.split("/")[0]
    return (
        f"GitHub · {repo}",
        "google.com" if owner == "googleapis" else owner,
        f"github.com/{repo}/releases/tag/",
    )


def is_live(item):
    """수집 직후, 캐시 복원 후, 전송 직전에 같은 원본·형식 조건을 확인한다."""
    try:
        if any(k in item for k in ("scenario", "demo", "example", "synthetic")):
            return False
        provider = item["provider"]
        url = item["url"]
        source, publisher, prefix = _origin(provider, url, item.get("package"))
        link = urlsplit(url)
        stamp = datetime.fromisoformat(item["published_at_utc"])
        return (
            item["source"] == source
            and item["publisher"] == publisher
            and item["official"] is (provider != "sky")
            and bool(item["title"].strip())
            and len(item["title"]) <= 350
            and _plain(item["title"]).casefold() not in DEMO_TITLES
            and isinstance(item.get("summary", ""), str)
            and len(item.get("summary", "")) <= 380
            and stamp.tzinfo is not None
            and 2000 <= stamp.year <= 2100
            and len(url) <= 1800
            and feeds.safe_url(url)
            and link.scheme == "https"
            and all(
                k.lower().startswith(("utm_", "mc_"))
                or k.lower() in {"fbclid", "gclid", "msclkid", "igshid", "ref_src"}
                for k, _ in parse_qsl(link.query, keep_blank_values=True)
            )
            and url.startswith("https://")
            and (link.netloc + link.path).startswith(prefix)
            and not re.search(r"[\x00-\x1f\x7f\\]|(?:^|/)\.\.(?:/|$)", unquote(url))
            and (
                provider != "github"
                or unquote(link.path.split("/tag/")[1]) == item["tag"]
            )
        )
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, OverflowError):
        return False


def _get(url):
    # 피드 안의 링크를 따라가지 않고 압축 해제된 응답의 크기도 제한한다.
    with requests.get(
        url,
        headers={"User-Agent": AGENT},
        stream=True,
        allow_redirects=False,
        timeout=8,
    ) as response:
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError("예상하지 못한 응답")
        data = bytearray()
        for chunk in response.iter_content(16384):
            data.extend(chunk)
            if len(data) > 1_000_000:
                raise ValueError("피드 크기 초과")
        return bytes(data)


def _plain(text):
    # 버전 비교식 <4.0 등은 보존한다.
    text = re.sub(r"</?[A-Za-z][^<>]*>", " ", unescape(text[:3000]))
    return " ".join(re.sub(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", " ", text).split())


def _row(provider, title, url, stamp, summary="", **extra):
    source, publisher, _ = _origin(provider, url, extra.get("package"))
    return dict(
        provider=provider,
        source=source,
        publisher=publisher,
        official=provider != "sky",
        title=_plain(title)[:350],
        url=url.strip(),
        published_at_utc=feeds.date_text(stamp),
        summary=_plain(summary)[:380],
        **extra,
    )


def _rss(provider):
    data = _get(RSS[provider])
    if b"<!DOCTYPE" in data.upper() or b"\x00" in data:
        raise ValueError("RSS 형식 오류")
    for entry in ElementTree.fromstring(data).findall("./channel/item")[:50]:
        title = entry.findtext("title") or ""
        url = entry.findtext("link") or ""
        if not title.strip():
            continue
        excerpt = ""
        if provider in ("bis", "openai_status"):
            excerpt = entry.findtext("description") or ""
        if provider == "openai_status":
            title = "OpenAI · " + title
            url = url.replace("status.openai.com//", "status.openai.com/")
        yield _row(provider, title, url, entry.findtext("pubDate"), excerpt)


def _release(package):
    repo = REPOS[package]
    obj = json.loads(_get(f"https://api.github.com/repos/{repo}/releases/latest"))
    tag = obj["tag_name"]
    changes = (obj.get("body") or "").splitlines()
    alerts = [
        line
        for line in changes
        if re.search(
            r"deprecat|breaking|removed|sunset|security|CVE-\d+", line, re.IGNORECASE
        )
    ]
    excerpt = " / ".join(
        (alerts or [s for s in changes if s.startswith(("* ", "- "))])[:2]
    )
    yield _row(
        "github",
        f"{package} {tag} release",
        obj["html_url"],
        obj["published_at"],
        excerpt,
        package=package,
        tag=tag,
    )


def _advisories():
    url = "https://api.github.com/advisories?type=reviewed&ecosystem=pip&per_page=30"
    for obj in json.loads(_get(url)):
        if obj["type"] != "reviewed" or obj.get("withdrawn_at"):
            continue
        ranges = [
            f"{v['package']['name']} {v['vulnerable_version_range']}"
            for v in obj["vulnerabilities"]
            if v["package"]["ecosystem"] == "pip"
        ]
        if ranges:
            title = f"{obj.get('cve_id') or obj['ghsa_id']} · 보안 취약점 · {obj['severity']}"
            yield _row(
                "ghsa",
                title,
                obj["html_url"],
                obj["published_at"],
                " · ".join([*ranges, obj["summary"]]),
            )


def _sec(ticker):
    # 기존 EDGAR Item 2.02 기준. 원본 캐시와 과거 공시 아카이브는 사용하지 않는다.
    cik = config.SEC_CIKS[ticker]
    data = json.loads(_get(f"{edgar.BASE}/CIK{cik}.json"))
    if int(data["cik"]) != int(cik):
        raise ValueError("CIK 불일치")
    recent = data["filings"]["recent"]
    for i, form in enumerate(recent["form"]):
        if form != "8-K" or "2.02" not in recent["items"][i].split(","):
            continue
        accession = recent["accessionNumber"][i].replace("-", "")
        doc = recent["primaryDocument"][i]
        stamp = recent["acceptanceDateTime"][i]
        title = f"{config.COMPANY_NAMES[ticker]} · 실적 발표 공시 · 8-K Item 2.02 · {stamp[:10]}"
        url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession}/{doc}"
        yield _row("sec", title, url, stamp)
        break


def collect() -> tuple[list[dict], dict[str, int | None]]:
    """동일 API의 호출은 직렬화한다. 실패 시 원문이나 예외를 기록하지 않는다."""

    def batch(jobs, pause=0):
        rows, status = [], {}
        limited = False
        for name, fetch in jobs.items():
            status[name] = None
            if limited:
                continue
            try:
                valid = [row for row in fetch() if is_live(row)]
                if valid:
                    rows.extend(valid)
                    status[name] = len(valid)
            except requests.HTTPError as error:
                limited = error.response is not None and error.response.status_code in (
                    403,
                    429,
                )
            except Exception:  # noqa: BLE001
                # 타임아웃·형식 변경 등 개별 실패. 예외에 URL을 포함할 수 있다.
                status[name] = None
            finally:
                if pause:
                    time.sleep(pause)
        return rows, status

    github = {pkg: lambda p=pkg: _release(p) for pkg in REPOS}
    github["GHSA"] = _advisories
    filings = {f"SEC {t}": lambda t=t: _sec(t) for t in config.SEC_CIKS}
    rows, status = [], {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        tasks = [pool.submit(batch, github), pool.submit(batch, filings, 0.25)]
        for name in RSS:
            tasks.append(pool.submit(batch, {name: lambda p=name: _rss(p)}))
        for task in tasks:
            result, counts = task.result()
            rows.extend(result)
            status.update(counts)
    return rows, status
