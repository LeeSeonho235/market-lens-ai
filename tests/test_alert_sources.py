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

    get = Mock(side_effect=fetch)
    monkeypatch.setattr(sources, "_get", get)
    monkeypatch.setattr(sources.time, "sleep", lambda _: None)
    rows, counts = sources.collect()
    assert len(rows) == counts.pop("fed") == 1
    assert rows[0]["published_at_utc"] == STAMP
    assert rows[0]["title"] == "Federal Reserve issues FOMC statement"
    assert set(counts.values()) == {None}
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


def test_release_repo_and_tag(monkeypatch):
    data = {
        "tag_name": "v5.0",
        "html_url": "https://github.com/pandas-dev/pandas/releases/tag/v5.0",
        "published_at": STAMP,
        "body": "* update\n* fix\n* deprecated API",
    }
    monkeypatch.setattr(sources, "_get", lambda _: json.dumps(data))
    (row,) = sources._release("Pandas")
    assert sources.is_live(row) and "deprecated API" in row["summary"]
    assert not sources.is_live(row | {"tag": "v4.9"})
    assert not sources.is_live(row | {"package": "OpenAI"})
