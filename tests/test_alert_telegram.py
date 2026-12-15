"""Telegram 테스트는 전부 가짜 연결에서 수행한다."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.alerts import ranking, telegram
from src.alerts.settings import Settings
from src.analysis.reactions import reaction_for, reaction_text

NOW = datetime(2026, 12, 15, 23, 0, tzinfo=UTC)
TOKEN = "1:" + "x" * 35
CHAT = "-123456789"
CARD = {
    "title": "Federal Reserve issues FOMC statement",
    "summary": "",
    "provider": "fed",
    "source": "Federal Reserve",
    "publisher": "federalreserve.gov",
    "official": True,
    "url": "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261215a.htm",
    "published_at_utc": "2026-12-15T15:00:00+00:00",
    "kind": "금리",
    "score": 90,
    "reasons": ["연준", "공식 발표"],
    "tickers": ["NVDA", "AMD"],
    "todo": "시행일을 확인하세요.",
}


@pytest.mark.parametrize(
    ("score", "level"), [(90, "긴급"), (89, "중요"), (60, "참고"), (59, "일반")]
)
def test_alert_kst_buttons_and_levels(score, level):
    msg = telegram.alert(dict(CARD, score=score))
    assert "parse_mode" not in msg and "chat_id" not in msg
    assert msg["link_preview_options"]["is_disabled"]
    for value in [
        level,
        f"{score}/100",
        "2026-12-16 00:00 KST",
        "NVDA, AMD",
        "공식 발표",
        CARD["todo"],
    ]:
        assert value in msg["text"]
    links = msg["reply_markup"]["inline_keyboard"]
    expected = f"{telegram.APP}/?article={telegram.article_key(CARD['url'])}"
    assert [row[0]["url"] for row in links] == [CARD["url"], expected]
    assert len(expected.split("=")[-1]) == 20


def test_plain_text_and_size():
    card = dict(
        CARD,
        summary=f"<b>원문</b>\n\u202ehttps://spam.invalid {TOKEN} a@example.org",
        sectors=["금융"],
        paths=[dict(reason="할부 부담", condition="전가율에 따라 다름", indicator="할부 금리")],
        reasons=["🔥" * 5000],
    )
    msg = telegram.alert(card)
    assert "원문" in msg["text"] and "할부 부담" in msg["text"]
    assert all(
        x not in msg["text"] for x in ("<b>", "spam", TOKEN, "a@example", "\u202e")
    )
    assert len(msg["text"].encode("utf-16-le")) <= 8192
    assert len(telegram._message(["🙂" * 5000])["text"].encode("utf-16-le")) <= 8192


@pytest.mark.parametrize(
    "change",
    [{"provider": "example"}, {"provider": "scenario"}, {"url": "javascript:bad"}],
)
def test_reject_unverified_alert_and_digest(change):
    card = dict(CARD, **change)
    with pytest.raises(ValueError):
        telegram.alert(card)
    with pytest.raises(ValueError):
        telegram.digest([card], 1, 1, NOW)


def test_digest_and_connection_check():
    msg = telegram.digest([CARD] * 7, 10, 7, NOW)
    assert "2026년 12월 16일 08:00 KST" in msg["text"]
    assert "수집 10건 · 관심 분야 7건 · 주요 뉴스 5건" in msg["text"]
    assert len(msg["reply_markup"]["inline_keyboard"]) == 6
    assert "주요 뉴스 0건" in telegram.digest([], 0, 0, NOW)["text"]
    assert "연결 테스트" in telegram.test_message(NOW)["text"]


@pytest.fixture
def api(monkeypatch):
    conn = Mock()
    clock = SimpleNamespace(sleep=Mock(), monotonic=lambda: 100)
    monkeypatch.setattr(telegram, "HTTPSConnection", Mock(return_value=conn))
    monkeypatch.setattr(telegram, "time", clock)
    monkeypatch.setattr(telegram, "_next_send", 0)
    return conn


def reply(status, **extra):
    data = {"ok": status == 200, **extra}
    return SimpleNamespace(status=status, read=lambda n: json.dumps(data).encode())


def deliver():
    return telegram.send(telegram.test_message(NOW), TOKEN, CHAT)


def test_invalid_credentials_do_not_connect(api):
    for token, chat in [
        ("", CHAT),
        (TOKEN, ""),
        (None, None),
        (TOKEN + "/", CHAT),
        (TOKEN, "bad"),
    ]:
        assert not telegram.send({}, token, chat)
    api.connect.assert_not_called()


def test_retry_after_and_pacing(api):
    api.getresponse.side_effect = [
        reply(429, parameters={"retry_after": 4}),
        reply(200),
        reply(200),
    ]
    assert deliver() and deliver()
    assert [args[0] for args, _ in telegram.time.sleep.call_args_list] == [4, 1]
    method, path, body, _ = api.request.call_args.args
    assert method == "POST" and path == f"/bot{TOKEN}/sendMessage"
    assert json.loads(body)["chat_id"] == CHAT


def test_long_flood_wait_blocks_next_card(api):
    api.getresponse.return_value = reply(429, parameters={"retry_after": 120})
    assert not deliver() and not deliver()
    assert api.request.call_count == 1
    telegram.time.sleep.assert_not_called()


def test_retry_bound_and_connect_failure(api):
    api.connect.side_effect = [TimeoutError(), None, None]
    api.getresponse.return_value = reply(503)
    assert not deliver()
    assert api.connect.call_count == 3 and api.request.call_count == 2


@pytest.mark.parametrize(
    "response",
    [reply(401), reply(200, ok=False), reply(302), TimeoutError(TOKEN + CHAT)],
)
def test_no_redirect_or_immediate_retry_on_ambiguous_result(
    api, response, caplog, capsys
):
    api.getresponse.side_effect = [response]
    assert not deliver()
    assert api.request.call_count == 1
    captured = capsys.readouterr()
    assert all(
        x not in captured.out + captured.err + caplog.text for x in (TOKEN, CHAT)
    )


def test_single_and_digest_share_real_history_without_portfolio_data():
    settings = Settings(tickers=("TSLA",), holdings=(), minimum=80, morning=True)
    statement = "The Committee decided to lower the target range for the federal funds rate by 1/4 percentage point"
    card = ranking.assess(dict(CARD, summary=statement), settings, NOW)
    report = reaction_for(card, "TSLA", as_of=NOW)
    assert report["status"] == "ok"
    text = reaction_text(report)
    assert "3/7" in text and "-3.54%" in text
    single = telegram.alert(card, settings)
    morning = telegram.digest([card], 1, 1, NOW, settings)
    for message in single, morning:
        assert text in message["text"]
        assert "할부" in message["text"] and "확인 · " in message["text"]
        assert "금융" in message["text"]
        assert telegram.WARNING in message["text"]
        assert "보유" not in message["text"] and "평단" not in message["text"]
        assert all(
            "TSLA" not in row[0]["url"]
            for row in message["reply_markup"]["inline_keyboard"]
        )


def test_optional_history_failure_preserves_source_and_summary(monkeypatch):
    monkeypatch.setattr(telegram, "reaction_for", Mock(side_effect=OSError("private-path")))
    payload = telegram.alert(CARD)
    text = payload["text"]
    assert "조회 실패" in text and "private-path" not in text
    assert CARD["title"] in text and "핵심 요약" in text
    assert payload["reply_markup"]["inline_keyboard"][0][0]["url"] == CARD["url"]


def test_digest_highlights_only_the_top_linked_event(monkeypatch):
    settings = Settings(tickers=("TSLA",), holdings=(), morning=True)
    get = Mock(return_value=dict(ticker="TSLA"))
    summary = Mock(side_effect=lambda r, compact: "5일 요약" if compact else "전체 기간")
    monkeypatch.setattr(telegram, "reaction_for", get)
    monkeypatch.setattr(telegram, "reaction_text", summary)
    sectors = ["금융", "유통·소비재"]
    path = dict(reason="한" * 160, condition="전" * 80, indicator="후" * 60)
    base = dict(CARD, title=CARD["title"] + "🔥" * 300, paths=[path], sectors=sectors)
    other = dict(
        base, title="사용자와 연결되지 않은 사건", links={},
        url=base["url"].replace("20261215a", "20261214a"),
    )
    msg = telegram.digest([other] + [base] * 4, 5, 5, NOW, settings)
    assert get.call_count == 4
    assert msg["reply_markup"]["inline_keyboard"][-1][0]["url"].endswith(telegram.article_key(base["url"]))
    assert msg["text"].count("전체 기간") == 1
    assert msg["text"].count("5일 요약") == 3
    assert msg["text"].count("Federal Reserve issues") == 4
    assert msg["text"].endswith(telegram.WARNING)
    assert len(msg["text"].encode("utf-16-le")) <= 8192
    assert len(msg["reply_markup"]["inline_keyboard"]) == 6


def test_digest_missing_direction_has_no_claim():
    message = telegram.digest([CARD], 1, 1, NOW, Settings(tickers=("TSLA",)))
    assert "방향" in message["text"] and "상승" not in message["text"]
    assert "조회 실패" not in message["text"]
