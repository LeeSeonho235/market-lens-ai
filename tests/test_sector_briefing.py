"""종목 시나리오와 섹터 경로. 가상 입력은 테스트 프로세스에서만 사용한다."""

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
import config
from src import db
from src.alerts import monitor, sources, telegram
from src.alerts.settings import KST, Settings
from src.analysis.reactions import reaction_for, reaction_text
from src.briefing import feeds, pipeline, sectors
from src.briefing.storage import Profile


def paths(title):
    card = sectors.analyze({"title": title}, ["TSLA"])
    assert "TSLA" not in card["links"]
    assert 0 < len(card["sectors"]) <= 3
    assert len(set(card["sectors"])) == len(card["sectors"])
    assert all(all(p.values()) for p in card["paths"])
    return " ".join(" ".join(p.values()) for p in card["paths"])


def test_transmission_channels():
    assert len(sectors.SECTORS) == 14
    assert sectors.classify({"title":"AI 클라우드 인공지능 서비스"}) == ["AI·클라우드"]
    dc = paths("AI 데이터센터 증설 계획 발표")
    assert all(term in dc for term in ("전력", "냉각", "서버", "메모리", "계획", "장기", "단기", "발주가 확정되지"))
    quantum = paths("양자 오류정정 연구 발표")
    assert "유료 계약" in quantum and "판단 보류" in quantum and "암호" in quantum
    cyber = paths("대규모 소프트웨어 보안 사고")
    assert all(term in cyber for term in ("복구비", "고객 이탈", "수요", "수주 여부"))
    food = paths("밀 가격 상승")
    assert all(term in food for term in ("제분", "제빵", "라면", "헤지", "재고", "환율", "전가"))
    assert sectors.classify({"title": "정례회의 개최"}) == []


def test_cross_channel_with_real_prices_and_mock_delivery(monkeypatch):
    monkeypatch.setattr(config, "IS_SYNTHETIC", False)
    monkeypatch.setattr(config, "DATA_MODE", "real")
    monkeypatch.setattr(db, "_DB_OVERRIDE", config.ROOT / "data/market_lens.db")
    monkeypatch.setattr(telegram, "send", lambda *a, **k: pytest.fail("외부 전송 시도"))
    # 실제 과거 연준 성명의 메타데이터를 테스트 안에서만 재구성한다.
    at = datetime(2025, 10, 29, 18, tzinfo=UTC)
    url = "https://www.federalreserve.gov/newsevents/pressreleases/monetary20251029a.htm"
    item = sources._row("fed", "Federal Reserve issues FOMC statement", url, at.isoformat(),
                        "The Committee decided to lower the target range for the federal funds rate by 1/4 percentage point")
    now = at + timedelta(minutes=5)
    settings = Settings(tickers=("TSLA",), holdings=(), minimum=80, morning=True)
    web, = pipeline.build([item], Profile(tickers=["TSLA"]), now=now).cards
    alert, _ = monitor.ranked([item], settings, now)[0]
    assert web["links"] == alert["links"] and list(web["links"]) == ["TSLA"]
    assert web["paths"] == alert["paths"] and web["sectors"] == ["금융"]
    assert web["score"] == alert["score"] == 95
    report = reaction_for(web, "TSLA", as_of=now)
    assert report["horizons"][5]["n"] == 6
    summary = reaction_text(report)
    stamp = int((at - timedelta(hours=2)).timestamp())
    state = monitor.History(started=stamp, checked=stamp)
    deliver = Mock(return_value=True)
    assert monitor.process([item], settings, state, now, deliver).sent == 1
    morning = now.astimezone(KST).replace(hour=8)
    assert monitor.process([item], settings, state, morning, deliver).digest_sent
    assert not monitor.process([item], settings, state, morning + timedelta(minutes=10), deliver).digest_sent
    assert deliver.call_count == 2
    for call in deliver.call_args_list:
        payload = call.args[0]
        assert summary in payload["text"]
        assert "보유" not in payload["text"]
        assert "과거 관측치" in payload["text"]
        links = [r[0]["url"] for r in payload["reply_markup"]["inline_keyboard"]]
        assert url in links and any(telegram.article_key(url) in u for u in links)
        assert not any("TSLA" in u for u in links)
    assert all(not sources.is_live(x) for x in pipeline.examples())
    assert not feeds.articles({"demo":{"items":pipeline.examples()}})


def test_independent_coverage_and_invalid_sources():
    row = {"title":"Tesla reports quarterly results", "publisher":"tesla.com"}
    assert not sectors.independent(row, dict(row, publisher="copy.com"))
    assert not sectors.independent(row, dict(row, title="Tesla results for the quarter"))
    for provider in ("nist", "nass", "efsa", "cisa"):
        fake = sources._row(provider,"뉴스 제목","https://unverified.invalid/article","2026-11-30T18:00:00Z")
        assert not sources.is_live(fake)


def test_raw_and_ranked_events_use_same_boundaries():
    from urllib.parse import quote

    def article(title):
        return dict(title=title, url="https://example.invalid/" + quote(title),
                    published_at_utc="2026-12-15T18:10:00Z")

    cut = article("Federal Reserve cuts interest rates by 25 basis points")
    other = article("연준 기준금리 25bp 인하 결정")
    wrong = [article("연준 기준금리 50bp 인하 결정"), article("연준 기준금리 25bp 인상 결정")]
    assert sectors.same_event(cut, other)
    assert not any(sectors.same_event(sectors.analyze(cut), sectors.analyze(i)) for i in wrong)
    assert not sectors.same_event(article("US tightens NVIDIA H20 chip export controls"),
                                  article("US tightens NVIDIA H200 chip export controls"))
    items = [article("Federal Reserve issues FOMC statement"), cut, other, *wrong]
    assert len(pipeline.build(items, Profile(tickers=["TSLA"])).cards) == 3
    settings = Settings(tickers=("TSLA",), holdings=(), minimum=80, morning=True)
    assert len(monitor.ranked(items, settings, datetime(2026, 12, 15, 19, tzinfo=UTC))) == 3
