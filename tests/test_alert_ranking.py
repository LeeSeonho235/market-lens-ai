"""알림 점수 회귀 검사. 공개 피드와 텔레그램은 호출하지 않는다."""

from datetime import UTC, datetime, timedelta

import pytest

from src.alerts import ranking
from src.alerts.settings import Settings

NOW = datetime(2026, 12, 15, 6, tzinfo=UTC)
DEFAULT = Settings()


@pytest.fixture(scope="module")
def inv():
    return ranking.inventory()


def rank(
    title,
    *,
    settings=DEFAULT,
    hours=0,
    official=True,
    corroborated=False,
    inv=None,
    **fields,
):
    item = dict(
        title=title,
        published_at_utc=(NOW - timedelta(hours=hours)).isoformat(),
        official=official,
        **fields,
    )
    return ranking.assess(item, settings, inv, NOW, corroborated)


def test_market_score_and_followup():
    first = rank("미국, 엔비디아 반도체 수출 규제 강화 발표")
    second = rank("US tightens export controls on NVIDIA AI chips", official=False)
    eased = rank("US eases export controls on NVIDIA AI chips")
    update = rank("미국, 엔비디아 반도체 수출 규제 강화 후속 발표")
    assert first["event"] == second["event"]
    assert first["event"] != eased["event"] and first["event"] != update["event"]
    assert first["kind"] == "반도체 수출 규제" and first["tickers"] == ["NVDA"]
    assert first["score"] == 95 and second["score"] == 88
    assert rank(first["title"], corroborated=True)["score"] == 100
    assert sum(int(r.split()[-1][:-1]) for r in first["reasons"]) == 95


@pytest.mark.parametrize(
    "hours, expected", [(0, 87), (2, 87), (3, 84), (6, 84), (7, 80)]
)
def test_freshness(hours, expected):
    assert (
        rank("AMD Reports Third Quarter 2026 Financial Results", hours=hours)["score"]
        == expected
    )


@pytest.mark.parametrize(
    "title",
    [
        "NVIDIA stock jumps on analyst price target",
        "Sponsored: OpenAI API pricing changes",
        "Rumor: US announces NVIDIA AI chip export controls",
        "연준 금리 인하 전망",
        "엔비디아 주가 급락",
        "Microsoft 클라우드 광고",
        "AMD to Report Fiscal Third Quarter 2026 Financial Results",
        "Tesla earnings preview",
        "OpenAir API shutdown",
        "Appleton reports quarterly results",
        "Polars <4.0 read_csv 지원 종료",
    ],
)
def test_unrelated_or_low_quality(title, inv):
    assert rank(title, inv=inv) is None


def test_settings_and_keywords():
    settings = Settings(tickers=("avgo",), keywords=("로봇",), exclude=("humanoid",))
    assert rank("NVIDIA reports quarterly results", settings=settings) is None
    assert rank("AVGO reports quarterly results", settings=settings)["tickers"] == [
        "AVGO"
    ]
    assert rank("Robotics model release", settings=settings)["score"] < 80
    assert rank("로봇 서비스 종료", settings=settings, summary="humanoid") is None
    assert rank("New machine learning library")["score"] < 60
    assert rank("NVIDIA and Tesla partnership", corroborated=True)["score"] < 60


def test_repository_range_and_api_evidence(inv):
    assert not inv.packages["pandas"].installed
    item = rank("Pandas <4.0 read_csv 지원 중단", inv=inv)
    assert item["score"] == 95 and item["kind"] == "지원 변경"
    assert "3.1.2" in item["project"] and "read_csv() · src/" in item["project"]
    assert "영향 범위 일치" in item["project"] and "대체 API" in item["todo"]
    outside = rank("Pandas <3.0 read_csv 지원 중단", inv=inv)
    assert outside["score"] < 60 and "영향 범위 밖" in outside["project"]
    unknown = rank("Pandas read_csv breaking change", inv=inv)
    assert (
        80 <= unknown["score"] < item["score"]
        and "적용 여부 미확인" in unknown["project"]
    )
    note = rank("Pandas v4.0 release", package="Pandas", tag="v4.0", inv=inv)
    assert note["score"] < 80 and note["event"] == "release/Pandas/v4.0"


def test_security_and_project_evidence_even_if_not_in_keywords(inv):
    title = "GHSA-xxxx · CVE-2026-12345 · 보안 취약점 · high"
    advisory = rank(
        title,
        summary="pandas <4.0 · read_csv security issue",
        settings=Settings(keywords=()),
        inv=inv,
    )
    assert advisory["score"] == 95 and advisory["kind"] == "보안"
    assert "패치" in advisory["todo"] and "read_csv()" in advisory["project"]
    assert (
        rank("Pandas patch for CVE-2026-12345", inv=inv)["event"] != advisory["event"]
    )
    assert rank(title, summary="unrelated <4.0", inv=inv) is None


def test_policy_and_service_notices(inv):
    assert rank("Federal Reserve issues FOMC statement", provider="fed")["score"] == 95
    assert rank("Fed cuts rates")["score"] == 95
    assert (
        rank(
            "Implementation of Certain Controls on Critical Quantum and Semiconductor Technologies",
            provider="bis",
        )["score"]
        == 95
    )
    assert rank("OpenAI changes API pricing", inv=inv)["score"] >= 80
    assert rank("OpenAI API pricing guide", inv=inv)["score"] < 60
    assert rank("Gemini API deprecation", inv=inv)["score"] >= 80
    title = "OpenAI · Elevated errors with Responses API background mode"
    investigating = rank(
        title, provider="openai_status", summary="Status: Investigating", inv=inv
    )
    assert investigating["score"] >= 90 and "OpenAI()" not in investigating["project"]
    assert (
        rank(title, provider="openai_status", summary="Status: Resolved", inv=inv)[
            "score"
        ]
        < 80
    )
    assert (
        rank(
            "OpenAI · Delays opening files in ChatGPT",
            provider="openai_status",
            inv=inv,
        )["project"]
        == ""
    )


def test_sec_and_issuer_are_same_event():
    sec = rank("Tesla · 실적 발표 공시 · 8-K Item 2.02 · 2026-10-21", provider="sec")
    issuer = rank("Tesla reports quarterly earnings")
    assert sec["score"] == 87 and sec["event"] == issuer["event"]
    assert rank("AMD CEO announces retirement")["score"] < 60
