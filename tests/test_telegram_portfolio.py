"""알림 통합 회귀 테스트. 네트워크와 실물 토큰을 사용하지 않는다."""

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from src.alerts import __main__ as cli
from src.alerts import monitor, telegram
from src.alerts.settings import KST, Settings
from src.economic_calendar import events
from src.ui.calendar_view import month_html

D = datetime(2026, 12, 23, 8, 12, tzinfo=KST)


def item(at, slug="one"):
    return {
        "title": "Federal Reserve issues FOMC statement",
        "source": "Federal Reserve",
        "summary": "",
        "provider": "fed",
        "official": True,
        "publisher": "federalreserve.gov",
        "url": "https://www.federalreserve.gov/newsevents/pressreleases/monetary"
        + slug
        + ".htm",
        "published_at_utc": at.astimezone(UTC).isoformat(),
    }


def profile():
    return Settings.model_validate_json(
        '{"holdings":["tsla"],"tickers":["NVDA"],"morning":true}'
    )


def test_shared_and_personal():
    s = profile()
    assert s.tracked == ("NVDA", "TSLA")
    card = monitor.ranking.assess(item(D), s, None, D)
    group = telegram.alert(card, s)["text"]
    assert (
        "NVDA" in group
        and "TSLA" in group
        and "보유" not in group
        and "관심 NVDA" not in group
    )
    personal = telegram.alert(card, s, private=True)["text"]
    assert "보유 TSLA" in personal and "관심 NVDA" in personal
    assert "시연용" in telegram.alert(card, s, sample=True)["text"]
    assert "시연용" not in group
    assert "보유" not in telegram.digest([card], 1, 1, D, s)["text"]


def test_holdings_only_match():
    ticker_only = dict(
        item(D),
        title="Tesla reports quarterly financial results",
        source="Sky News Business",
        publisher="sky.com",
        provider="sky",
        official=False,
        url="https://news.sky.com/story/tesla-release",
    )
    settings = Settings(tickers=(), holdings=("TSLA",), keywords=())
    card = monitor.ranking.assess(ticker_only, settings, None, D)
    assert card["tickers"] == ["TSLA"] and card["kind"] == "실적"
    assert "인도량" in telegram.alert(card, settings)["text"]
    assert (
        monitor.ranking.assess(ticker_only, Settings(tickers=(), keywords=()), None, D)
        is None
    )


def test_overnight_bounds_and_delivery(monkeypatch):
    monkeypatch.setattr(monitor.ranking, "inventory", lambda: None)
    s = profile()
    send = Mock(return_value=True)
    end = D.replace(minute=0)
    begin = end - timedelta(hours=11)
    hist = monitor.History(
        started=int((begin - timedelta(hours=1)).timestamp()),
        checked=int(end.timestamp()),
    )
    rows = [
        item(begin - timedelta(seconds=1), "early"),
        item(begin, "start"),
        item(end, "late"),
    ]
    report = monitor.process(rows, s, hist, D, send, private=True)
    assert report.digest_sent
    msg = send.call_args.args[0]
    assert "밤사이 수집 1건" in msg["text"] and "보유 TSLA" in msg["text"]
    assert "PCE" in msg["text"] and "GDP" in msg["text"]
    assert msg["reply_markup"]["inline_keyboard"][0][0]["url"] == rows[1]["url"]
    assert "holdings" not in hist.model_dump_json()
    assert not monitor.process(
        rows, s, hist, D + timedelta(minutes=10), send
    ).digest_sent


def test_partial_empty_and_disabled(monkeypatch):
    monkeypatch.setattr(monitor.ranking, "inventory", lambda: None)
    started = int((D - timedelta(hours=1)).timestamp())
    hist = monitor.History(started=started, checked=started)
    send = Mock(return_value=True)
    assert not monitor.process([], Settings(), hist, D, send).digest_sent
    assert monitor.process([], profile(), hist, D, send).digest_sent
    text = send.call_args.args[0]["text"]
    assert "부분 리포트" in text and "충족한 뉴스가 없습니다" in text
    assert send.call_count == 1


@pytest.mark.parametrize(
    "chat,private", [("-100111", False), ("-777", False), ("777", True)]
)
def test_sample_cli_and_privacy(monkeypatch, chat, private, capsys):
    token = "1234:" + "a" * 28
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", token)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", chat)
    monkeypatch.setenv(
        "NEWS_SETTINGS", json.dumps({"holdings": ["TSLA"], "tickers": ["AMD"]})
    )
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    send = Mock(return_value=True)
    monkeypatch.setattr(telegram, "send", send)
    monkeypatch.setattr(monitor.ranking, "inventory", lambda: None)
    monkeypatch.setattr(
        cli.sources,
        "collect",
        lambda **kwargs: ([item(datetime.now(KST) - timedelta(minutes=2))], {}),
    )
    assert cli.run("sample") == 0
    body = send.call_args.args[0]["text"]
    assert ("보유 TSLA" in body) == private
    assert "TSLA" in body and "시연용" in body
    logs = capsys.readouterr().out
    assert all(field not in logs for field in (token, chat, "TSLA", "AMD"))


def test_invalid_holdings_rejected():
    for value in ("$<b>", "DEMO\nBAD", " ", "X" * 40):
        with pytest.raises(ValidationError):
            Settings(holdings=(value,))


def test_calendar_month_markup_and_filter():
    data = events()
    html = month_html((2026, 12), data, D.date())
    assert 'aria-label="12월 10일' in html and "중요도 90점" in html
    assert html.count('class="record" data-day="23"') == 2
    filtered = month_html((2026, 12), [x for x in data if x.score >= 90], D.date())
    assert "FOMC 기준금리 결정" in filtered and "CPI" not in filtered
    assert "필터에 맞는 일정이 없습니다" in month_html((2026, 12), [], D.date())
