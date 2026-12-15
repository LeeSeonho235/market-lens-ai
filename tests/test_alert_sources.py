"""외부 연결 없이 공식 API 형식과 캐시의 신뢰 경계를 검사한다."""

import json
from unittest.mock import MagicMock, Mock

import pytest
import requests

from src.alerts import sources
from src.briefing import pipeline

URL = "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261215a.htm"
STAMP = "2026-12-15T15:00:00+00:00"


def test_partial_failure_timeouts_and_rate_limits(monkeypatch):
    rss = f"""<rss><channel><item>
        <title>&lt;b&gt;Federal Reserve issues FOMC statement&lt;/b&gt;</title>
        <link>{URL}</link><pubDate>Tue, 15 Dec 2026 10:00:00 -0500</pubDate>
        </item><item><title>Missing date</title><link>{URL}</link></item>
        </channel></rss>"""

    def fetch(url):
        if url == sources.RSS["fed"]:
            return rss.encode()
        if url.startswith("https://api.github.com/"):
            raise requests.HTTPError(response=Mock(status_code=429))
        raise requests.Timeout()

    monkeypatch.setattr(sources, "decision_summary", lambda _: "")
    get = Mock(side_effect=fetch)
    monkeypatch.setattr(sources, "_get", get)
    monkeypatch.setattr(sources.time, "sleep", lambda _: None)
    rows, counts = sources.collect()
    assert len(rows) == counts.pop("fed") == 1
    assert rows[0]["published_at_utc"] == STAMP
    assert rows[0]["title"] == "Federal Reserve issues FOMC statement"
    assert counts["GHSA"] == "HTTP 429"
    assert counts["SEC TSLA"] == counts["Quotelinks TSLA"] == "시간 초과"
    assert set(counts.values()) == {"HTTP 429", "시간 초과"}
    assert sum("api.github.com" in c.args[0] for c in get.call_args_list) == 1


def test_untrusted_links_and_examples():
    row = sources._row("fed", "Federal Reserve issues FOMC statement", URL, STAMP)
    assert sources.is_live(row)
    for item in pipeline.examples():
        assert not sources.is_live(item)
        assert not sources.is_live(row | {"title": item["title"]})
    for change in (
        {"provider": "example"},
        {"demo": True},
        {"scenario": "nvda_remote_access"},
        {"publisher": "fake"},
        {"url": "javascript:alert(1)"},
        {"url": URL.replace(".gov/", ".gov@fake.com/")},
        {"url": URL + "/%2e%2e/"},
        {"url": URL + "?token=secret"},
        {"url": URL.replace("https:", "http:")},
        {"published_at_utc": "2026-12-15T15:00:00"},
    ):
        assert not sources.is_live(row | change)


def test_redirects_size_and_xml(monkeypatch):
    response = MagicMock()
    response.__enter__.return_value = response
    get = Mock(return_value=response)
    monkeypatch.setattr(requests, "get", get)
    for code, content in (
        (302, b""),
        (200, b"x" * 1_000_001),
        (200, b"<!DOCTYPE rss><rss/>"),
    ):
        response.status_code = code
        response.iter_content.return_value = [content]
        with pytest.raises(ValueError):
            list(sources._rss("fed"))
        assert get.call_args.kwargs["allow_redirects"] is False


def test_sec_only_results(monkeypatch):
    records = {
        "form": ["8-K", "8-K"],
        "items": ["1.01", "2.02,9.01"],
        "accessionNumber": ["", "0000123-26-123456"],
        "primaryDocument": ["", "report.htm"],
        "acceptanceDateTime": ["", STAMP],
    }
    data = {"cik": 1045810, "filings": {"recent": records}}
    monkeypatch.setattr(sources, "_get", lambda _: json.dumps(data))
    (row,) = sources._sec("NVDA")
    assert sources.is_live(row) and "NVIDIA" in row["title"]
    assert row["publisher"] == "nvidia.com"
    assert row["url"].endswith("/1045810/000012326123456/report.htm")


def test_reviewed_pip_advisories(monkeypatch):
    advisory = {
        "type": "reviewed",
        "severity": "high",
        "ghsa_id": "GHSA-1234-1234-1234",
        "html_url": "https://github.com/advisories/GHSA-1234-1234-1234",
        "published_at": STAMP,
        "summary": "CSV",
        "vulnerabilities": [
            {
                "package": {"ecosystem": "pip", "name": "pandas"},
                "vulnerable_version_range": ">= 2, < 4",
            }
        ],
    }
    data = [
        advisory,
        advisory | {"withdrawn_at": STAMP},
        advisory | {"type": "unreviewed"},
    ]
    monkeypatch.setattr(sources, "_get", lambda _: json.dumps(data))
    (row,) = sources._advisories()
    assert sources.is_live(row) and "pandas >= 2, < 4" in row["summary"]


def test_cached_package_release_is_not_a_live_source():
    row = {
        "title": "Pandas v5.0 release",
        "provider": "github",
        "package": "Pandas",
        "tag": "v5.0",
        "official": True,
        "publisher": "pandas-dev",
        "url": "https://github.com/pandas-dev/pandas/releases/tag/v5.0",
        "source": "GitHub · pandas-dev/pandas",
        "published_at_utc": STAMP,
    }
    assert not sources.is_live(row)
    assert not sources.is_live(row | {"provider": "ghsa"})


def test_only_recent_official_fed_decision_can_add_evidence(monkeypatch):
    from datetime import datetime

    times = [
        "Sun, 13 Dec 2026 10:00:00 -0500",
        "Tue, 15 Dec 2026 10:00:00 -0500",
        "Tue, 15 Dec 2026 09:00:00 -0500",
    ]
    rows = "".join(
        f"<item><title>Federal Reserve issues FOMC statement</title>"
        f"<link>{URL}</link><pubDate>{stamp}</pubDate></item>" for stamp in times
    )
    rss = f"<rss><channel>{rows}</channel></rss>"
    monkeypatch.setattr(sources, "_get", lambda _: rss.encode())
    monkeypatch.setattr(sources.time, "time", lambda: datetime.fromisoformat(STAMP).timestamp())
    text = "The Committee decided to lower the target range for the federal funds rate by 1/4 percentage point"
    read = Mock(return_value=text)
    monkeypatch.setattr(sources, "decision_summary", read)
    assert [r["summary"] for r in sources._rss("fed")] == ["", text, ""]
    read.assert_called_once_with(URL)
    read.side_effect = requests.Timeout()
    assert all(not r["summary"] for r in sources._rss("fed"))
    assert read.call_count == 2


@pytest.mark.parametrize(
    "name,url",
    [
        ("cisa", "https://www.cisa.gov/news-events/alerts/2026/12/15/example"),
        ("nist", "https://www.nist.gov/news-events/news/2026/12/example"),
        ("nass", "https://www.nass.usda.gov/Newsroom/2026/12/example"),
    ],
)
def test_official_feed_metadata_scope(monkeypatch, name, url):
    rss = f"""<rss><channel><item><title>Updates</title><link>{url}</link>
      <pubDate>Tue, 15 Dec 2026 10:00:00 -0500</pubDate><description>skip</description>
    </item></channel></rss>"""
    monkeypatch.setattr(sources, "_get", lambda _: rss.encode())
    row, = sources._rss(name)
    assert sources.is_live(row) and row["summary"] == ""
    assert not sources.is_live(row | {"url": url.replace(".gov/", ".gov.example/")})


def backup_data(ticker):
    cik = int(sources.config.SEC_CIKS[ticker])
    return {
        "symbol": ticker,
        "cik": cik,
        "filings": [
            {
                "form": "8-K",
                "items": ["2.02", "9.01"],
                "accession": "0001045810-26-000001",
                "primary_document": "report.htm",
                "accepted": STAMP,
                "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/000104581026000001/report.htm",
            }
        ],
    }


@pytest.mark.parametrize("code", [403, 429])
def test_sec_limits_backup_and_cooldown(monkeypatch, code):
    def fetch(url):
        if url.startswith(sources.edgar.BASE):
            assert url == "https://data.sec.gov/submissions/CIK0001045810.json"
            raise requests.HTTPError("do not log", response=Mock(status_code=code))
        ticker = url.split("/")[-1].split("?")[0]
        assert (
            url == f"https://api.quotelinks.com/v1/filings/{ticker}?form=8-K&limit=20"
        )
        return json.dumps(backup_data(ticker))

    get = Mock(side_effect=fetch)
    sleep = Mock()
    monkeypatch.setattr(sources, "_get", get)
    monkeypatch.setattr(sources.time, "sleep", sleep)
    monkeypatch.setattr(sources.time, "time", lambda: 10000)
    checks = {}
    rows, status = sources._filings(checks)
    assert len(rows) == 5 and get.call_count == 6
    assert status["SEC NVDA"] == f"HTTP {code}"
    assert status["SEC TSLA"] == "보류(호출 제한)"
    assert status["Quotelinks TSLA"] == 1
    assert "do not log" not in str(status)
    assert all(sources.is_live(row) and not row["official"] for row in rows)
    assert rows[0]["publisher"] == "nvidia.com" and rows[0]["published_at_utc"] == STAMP
    assert all(c.args[0] >= 0.5 for c in sleep.call_args_list)
    assert checks == dict.fromkeys(sources.config.SEC_CIKS, 10000)
    rows, status = sources._filings(checks)
    assert rows == [] and status["Quotelinks NVDA"] == "재조회 대기"
    assert get.call_count == 7
    monkeypatch.setattr(sources.time, "time", lambda: 13600)
    assert len(sources._filings(checks)[0]) == 5


def test_sec_retry_and_valid_empty_results(monkeypatch):
    empty = lambda t: json.dumps(
        {
            "cik": int(sources.config.SEC_CIKS[t]),
            "filings": {"recent": {"form": ["10-Q"]}},
        }
    )
    get = Mock(
        side_effect=[
            requests.Timeout(),
            empty("NVDA"),
            requests.HTTPError(response=Mock(status_code=503, headers={})),
            empty("TSLA"),
            empty("AAPL"),
            empty("MSFT"),
            empty("AMD"),
        ]
    )
    monkeypatch.setattr(sources, "_get", get)
    monkeypatch.setattr(sources.time, "sleep", lambda _: None)
    rows, status = sources._filings({})
    assert rows == [] and get.call_count == 7
    assert status == {f"SEC {ticker}": 0 for ticker in sources.config.SEC_CIKS}


def test_sec_backup_for_failed_ticker_only(monkeypatch):
    def fetch(url):
        if url.startswith(sources.edgar.BASE):
            ticker = next(t for t, cik in sources.config.SEC_CIKS.items() if cik in url)
            if ticker == "MSFT":
                raise requests.HTTPError(
                    response=Mock(status_code=503, headers={"Retry-After": "60"})
                )
            return json.dumps(
                {
                    "cik": int(sources.config.SEC_CIKS[ticker]),
                    "filings": {"recent": {"form": ["10-Q"]}},
                }
            )
        assert "filings/MSFT?" in url
        raise requests.HTTPError(response=Mock(status_code=429))

    get = Mock(side_effect=fetch)
    monkeypatch.setattr(sources, "_get", get)
    monkeypatch.setattr(sources.time, "sleep", lambda _: None)
    rows, status = sources._filings({})
    assert rows == [] and get.call_count == 6 and status["SEC AMD"] == 0
    assert status["SEC MSFT"] == "HTTP 503" and status["Quotelinks MSFT"] == "HTTP 429"


@pytest.mark.parametrize(
    "change",
    [
        {"symbol": "TSLA"},
        {"cik": 1},
        {"url": "https://example.com/"},
        {"accession": "../bad"},
        {"accepted": "unknown"},
        {"primary_document": "../bad.htm"},
    ],
)
def test_backup_rejects_untrusted_records(monkeypatch, change):
    data = backup_data("NVDA")
    if "symbol" in change or "cik" in change:
        data.update(change)
    else:
        data["filings"][0].update(change)
    monkeypatch.setattr(sources, "_get", lambda _: json.dumps(data))
    with pytest.raises(ValueError):
        list(sources._backup("NVDA"))


def test_contact_header_stays_at_sec(monkeypatch):
    contact = "MarketLensAI Admin alerts@example.org"
    monkeypatch.setattr(sources.config, "SEC_USER_AGENT", contact)
    response = MagicMock()
    response.__enter__.return_value = response
    response.status_code = 200
    get = Mock(return_value=response)
    monkeypatch.setattr(requests, "get", get)
    sources._get(sources.edgar.BASE + "CIK0001045810.json")
    assert get.call_args.kwargs["headers"]["User-Agent"] == contact
    assert not get.call_args.kwargs["allow_redirects"]
    for url in ("https://api.quotelinks.com/v1/filings/NVDA", sources.RSS["fed"]):
        sources._get(url)
        assert contact not in str(get.call_args)
    monkeypatch.setattr(sources.config, "SEC_USER_AGENT", contact + "\r\nBad: value")
    sources._get(sources.edgar.BASE + "CIK0001045810.json")
    assert get.call_args.kwargs["headers"]["User-Agent"] == sources.AGENT
