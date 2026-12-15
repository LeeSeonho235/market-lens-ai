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
SECONDARY = {"sky", "quotelinks"}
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
    if provider in ("sec", "quotelinks"):
        cik = urlsplit(url).path.split("/")[4]
        source = "SEC EDGAR" if provider == "sec" else "Quotelinks · SEC 공시"
        return source, ISSUERS[cik], f"www.sec.gov/Archives/edgar/data/{cik}/"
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
            and item["official"] is (provider not in SECONDARY)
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
    headers = {"User-Agent": AGENT}
    if url.startswith(edgar.BASE):
        # 연락처를 다른 피드나 예비 공급자에 보내지 않는다.
        contact = config.SEC_USER_AGENT
        if (
            contact
            and contact.isascii()
            and contact.isprintable()
            and len(contact) <= 250
        ):
            headers["User-Agent"] = contact
        headers["Accept-Encoding"] = "gzip, deflate"
    with requests.get(
        url,
        headers=headers,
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
        official=provider not in SECONDARY,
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


def _filing(provider, ticker, accession, doc, stamp):
    # 원문은 항상 고정 SEC 경로로 조립한다. 외부에서 제공한 URL로 요청하지 않는다.
    if not re.fullmatch(r"[0-9]{1,10}-[0-9]{2}-[0-9]{6}", accession):
        raise ValueError("공시 번호 오류")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}\.html?", doc) or not feeds.date_text(
        stamp
    ):
        raise ValueError("공시 문서 또는 시각 오류")
    cik = int(config.SEC_CIKS[ticker])
    title = f"{config.COMPANY_NAMES[ticker]} · 실적 발표 공시 · 8-K Item 2.02 · {stamp[:10]}"
    url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{doc}"
    return _row(provider, title, url, stamp)


def _sec(ticker):
    cik = config.SEC_CIKS[ticker]
    url = f"{edgar.BASE}CIK{cik}.json"
    # 일시적인 통신 장애만 한 번 재시도한다. 접근 제한은 즉시 존중한다.
    try:
        raw = _get(url)
    except (requests.Timeout, requests.ConnectionError, requests.HTTPError) as exc:
        if isinstance(exc, requests.HTTPError) and (
            exc.response is None
            or exc.response.status_code not in (500, 502, 503, 504)
            or exc.response.headers.get("Retry-After")
        ):
            raise
        time.sleep(1)
        raw = _get(url)
    data = json.loads(raw)
    if int(data["cik"]) != int(cik):
        raise ValueError("CIK 불일치")
    recent = data["filings"]["recent"]
    if not isinstance(recent["form"], list) or not recent["form"]:
        raise ValueError("공시 목록 오류")
    for i, form in enumerate(recent["form"]):
        if form == "8-K" and "2.02" in (
            v.strip() for v in recent["items"][i].split(",")
        ):
            yield _filing(
                "sec",
                ticker,
                recent["accessionNumber"][i],
                recent["primaryDocument"][i],
                recent["acceptanceDateTime"][i],
            )
            break


def _backup(ticker):
    data = json.loads(
        _get(f"https://api.quotelinks.com/v1/filings/{ticker}?form=8-K&limit=20")
    )
    if data["symbol"] != ticker or int(data["cik"]) != int(config.SEC_CIKS[ticker]):
        raise ValueError("종목 불일치")
    if not isinstance(data["filings"], list) or not data["filings"]:
        raise ValueError("공시 목록 오류")
    for filing in data["filings"]:
        if (
            filing["form"] != "8-K"
            or not isinstance(filing["items"], list)
            or "2.02" not in filing["items"]
        ):
            continue
        row = _filing(
            "quotelinks",
            ticker,
            filing["accession"],
            filing["primary_document"],
            filing["accepted"],
        )
        if filing["url"] != row["url"]:
            raise ValueError("원문 불일치")
        yield row
        break


def _batch(jobs, pause=0, *, filings=False):
    """오류 원문과 헤더는 공개하지 않는다. 차단 뒤의 미호출 항목을 분리한다."""
    rows, status = [], {}
    limited = False
    for name, fetch in jobs.items():
        if limited:
            status[name] = "보류(호출 제한)"
            continue
        try:
            candidates = list(fetch())
            valid = [row for row in candidates if is_live(row)]
            if valid or (filings and not candidates):
                rows.extend(valid)
                status[name] = len(valid)
            else:
                status[name] = "유효 항목 없음"
        except requests.HTTPError as error:
            code = error.response.status_code if error.response is not None else 0
            limited = code in (403, 429)
            status[name] = f"HTTP {code}" if code else "HTTP 오류"
        except requests.Timeout:
            status[name] = "시간 초과"
        except requests.RequestException:
            status[name] = "연결 오류"
        except Exception:  # noqa: BLE001
            status[name] = "응답 형식 오류"
        if pause and not limited:
            time.sleep(pause)
    return rows, status


def _filings(backup_checked):
    direct = {f"SEC {t}": lambda t=t: _sec(t) for t in config.SEC_CIKS}
    rows, status = _batch(direct, 0.25, filings=True)
    now = int(time.time())
    backup = {}
    for ticker in config.SEC_CIKS:
        if isinstance(status[f"SEC {ticker}"], int):
            continue
        name = f"Quotelinks {ticker}"
        # 하루 한 번 갱신되는 예비 출처는 직접 수집이 실패할 때 시간당 최대 한 번 재확인한다.
        if 0 <= now - backup_checked.get(ticker, 0) < 3600:
            status[name] = "재조회 대기"
            continue
        backup[name] = lambda t=ticker: _backup(t)
    extra, counts = _batch(backup, 0.65, filings=True)
    for ticker in config.SEC_CIKS:
        if isinstance(counts.get(f"Quotelinks {ticker}"), int):
            backup_checked[ticker] = now
    return rows + extra, status | counts


def collect(*, backup_checked=None) -> tuple[list[dict], dict[str, int | str]]:
    """각 API는 직렬 호출한다. 개별 출처의 실패로 다른 출처를 중단하지 않는다."""
    github = {pkg: lambda p=pkg: _release(p) for pkg in REPOS}
    github["GHSA"] = _advisories
    rows, status = [], {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        tasks = [
            pool.submit(_batch, github),
            pool.submit(_filings, {} if backup_checked is None else backup_checked),
        ]
        for name in RSS:
            tasks.append(pool.submit(_batch, {name: lambda p=name: _rss(p)}))
        for task in tasks:
            result, counts = task.result()
            rows.extend(result)
            status.update(counts)
    return rows, status
