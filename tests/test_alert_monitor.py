"""공개 피드와 Telegram을 모의 처리한 실행 경계 검사."""

import hashlib
import json
import shutil
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest

import config
from src.alerts import __main__ as cli
from src.alerts import monitor
from src.alerts.monitor import History, process
from src.alerts.settings import KST, Settings
from src.briefing import pipeline

NOW = datetime(2026, 12, 15, 10, tzinfo=KST)
TEN = timedelta(minutes=10)
DEFAULT = Settings()


def fed(at=NOW):
    return {
        "title": "Federal Reserve issues FOMC statement",
        "summary": "",
        "provider": "fed",
        "source": "Federal Reserve",
        "publisher": "federalreserve.gov",
        "official": True,
        "url": "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261215a.htm",
        "published_at_utc": at.astimezone(UTC).isoformat(),
    }


def sky(title, slug, at=NOW):
    return dict(
        fed(at),
        title=title,
        provider="sky",
        source="Sky News Business",
        publisher="sky.com",
        official=False,
        url=f"https://news.sky.com/story/{slug}",
    )


def history(at=NOW):
    stamp = int((at - TEN).timestamp())
    return History(started=stamp, checked=stamp)


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(monitor.ranking, "inventory", lambda: None)


def test_cold_expired_corrupt_cache_and_old_items(tmp_path, quick):
    path = tmp_path / "state.json"
    send = Mock(return_value=True)
    for contents in (None, "{", history(NOW - timedelta(days=1)).model_dump_json()):
        if contents:
            path.write_text(contents)
        hist = History.restore(path, int(NOW.timestamp()))
        assert process([fed()], DEFAULT, hist, NOW, send).cold
        process([fed(), fed(NOW + TEN * 2)], DEFAULT, hist, NOW + TEN, send)
        assert not hist.rows
    hist = history(NOW - timedelta(days=1))
    process(
        [fed(NOW - timedelta(hours=7)), *pipeline.examples()], DEFAULT, hist, NOW, send
    )
    send.assert_not_called()


def test_story_consolidation_and_fresh_followup(quick):
    row = fed()
    second = sky("Fed cuts interest rates", "rates")
    tracked = dict(row, url=row["url"] + "?utm_source=web&gclid=1#top")
    hist = history()
    send = Mock(return_value=True)
    result = process([tracked, row, second], DEFAULT, hist, NOW, send)
    assert result.sent == 1 and len(hist.rows) == 2
    (payload,) = send.call_args.args
    assert "100/100" in payload["text"] and "복수 출처" in payload["text"]
    assert payload["reply_markup"]["inline_keyboard"][0][0]["url"] == row["url"]
    followup = sky("Correction: Fed cuts interest rates", "correction", NOW + TEN)
    assert process([followup], DEFAULT, hist, NOW + TEN, send).sent == 1


def test_similar_titles_and_distinct_versions(quick):
    titles = [
        "OpenAI removes legacy Responses API version 2 with immediate effect",
        "OpenAI removes legacy Responses API version 2 with immediate effect!",
        "OpenAI removes legacy Responses API version 3 with immediate effect",
    ]
    rows = [sky(title, str(i)) for i, title in enumerate(titles)]
    assert len(monitor.ranked(rows, DEFAULT, None, NOW)) == 2
    assert (
        monitor.clean_url("https://a.co/p?id=7&utm_campaign=1&fbclid=a#x")
        == "https://a.co/p?id=7"
    )


def test_partial_failure_and_retry_after_restart(tmp_path, quick):
    path = tmp_path / "history.json"
    hist = history()
    config = Settings(exclude=("private-choice",))
    send = Mock(side_effect=[True, False, True])
    rows = [fed(), sky("NVIDIA reports quarterly earnings", "results")]
    result = process(rows, config, hist, NOW, send)
    assert result.failed and result.sent == 1 and not hist.ordinary
    hist.save(path)
    assert "private-choice" not in path.read_text()
    hist = History.restore(path, int((NOW + TEN).timestamp()))
    assert process([], config, hist, NOW + TEN, send).sent == hist.ordinary == 1
    hist.save(path)
    hist = History.restore(path, int((NOW + TEN * 2).timestamp()))
    assert not process(rows, config, hist, NOW + TEN * 2, send).sent
    assert send.call_count == 3


def test_limits_kst_and_new_day(quick):
    assert not DEFAULT.allows(89, NOW.replace(hour=23).astimezone(UTC), 0)
    assert not DEFAULT.allows(89, NOW.replace(hour=6, minute=59), 0)
    assert DEFAULT.allows(80, NOW.replace(hour=7), 9)
    assert not DEFAULT.allows(89, NOW, 10)
    assert DEFAULT.allows(90, NOW.replace(hour=0), 10)
    assert not Settings(urgent_only=True).allows(89, NOW, 0)
    assert not Settings(minimum=95).allows(94, NOW, 0)
    assert not Settings(quiet_start=9, quiet_end=12).allows(80, NOW, 0)
    hist = history()
    hist.day, hist.ordinary = "2026-12-14", 10
    send = Mock(return_value=True)
    rows = [
        sky(f"{company} reports quarterly results", company)
        for company in ("AMD", "NVIDIA")
    ]
    assert (
        process(rows, Settings(daily_limit=1), hist, NOW, send).sent
        == hist.ordinary
        == 1
    )


def test_digest_after_delay_retry_and_once_per_day(quick):
    end = NOW.replace(hour=8)
    night = end - timedelta(hours=8)
    settings = Settings(morning=True)
    hist = history(night)
    send = Mock(side_effect=[True, False, True])
    rows = [fed(night), sky("Unrelated local event", "local", night)]
    assert process(rows, settings, hist, night, send).sent == 1
    assert not process([], DEFAULT, hist, end, send).digest_sent
    assert process([], settings, hist, end + TEN, send).failed
    assert process([], settings, hist, end + 2 * TEN, send).digest_sent
    assert "수집 2건 · 관심 분야 1건 · 주요 뉴스 1건" in send.call_args.args[0]["text"]
    restored = History.model_validate_json(hist.model_dump_json())
    assert not process([], settings, restored, end + 3 * TEN, send).digest_sent
    assert send.call_count == 3


@pytest.mark.parametrize(
    "settings",
    [
        {"minimum": 101},
        {"quiet_start": 24},
        {"urgent_only": "false"},
        {"morningg": True},
    ],
)
def test_settings_reject_typos(settings):
    with pytest.raises(ValueError):
        Settings.model_validate_json(json.dumps(settings))


def test_cli_no_secrets_dry_run_and_connection_test(
    tmp_path, monkeypatch, capsys, quick
):
    path = tmp_path / "run.json"
    monkeypatch.setattr(cli, "HISTORY", path)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setenv(
        "NEWS_SETTINGS", '{"keywords":["금리"],"exclude":["private-choice"]}'
    )
    send = Mock(return_value=True)
    collect = Mock(
        return_value=([fed(datetime.now(UTC) - TEN)], {"fed": 1, "other": None})
    )
    monkeypatch.setattr(cli.telegram, "send", send)
    monkeypatch.setattr(cli.sources, "collect", collect)
    assert cli.run("monitor") == cli.run("test") == 1
    assert cli.run("dry-run") == 0 and not path.exists()
    send.assert_not_called()
    token, chat = "123:" + "x" * 30, "-123456789"
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", token)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", chat)
    assert cli.run("test") == 0
    assert collect.call_count == 1 and "연결 테스트" in send.call_args.args[0]["text"]
    assert cli.run("monitor") == 0 and path.exists()
    collect.return_value = [], {"fed": None}
    assert cli.run("monitor") == 1 and send.call_count == 1
    output = capsys.readouterr().out + path.read_text()
    assert all(s not in output for s in (token, chat, "private-choice"))


def test_actions_and_original_database():
    workflow = (config.ROOT / ".github/workflows/news-alerts.yml").read_text()
    assert 'cron: "3,13,23,33,43,53 * * * *"' in workflow
    assert "workflow_dispatch:" in workflow and "branches: [main]" in workflow
    assert 'paths: [".github/workflows/news-alerts.yml"]' in workflow
    assert (
        "github.event_name == 'schedule' && 'monitor' || inputs.mode || 'dry-run'"
        in workflow
    )
    assert "secrets.SEC_USER_AGENT" in workflow
    assert workflow.count("env.MODE != 'dry-run' && secrets.TELEGRAM_") == 2
    assert "contents: read" in workflow and ": write" not in workflow
    assert "cancel-in-progress: false" in workflow and "timeout-minutes:" in workflow
    assert "cache/restore@" in workflow and "cache/save@" in workflow
    assert "vars.NEWS_ENABLED" in workflow and "default: dry-run" in workflow
    assert "python -m src.alerts" in workflow and "git push" not in workflow
    original = config.ROOT / "data/market_lens.db"
    assert (
        hashlib.sha256(original.read_bytes()).hexdigest()
        == "9b737ae7b664092387fc0fb14a7501b256e1df8f6d556459feb4bdea6e758ae3"
    )


def test_six_bundled_gemini_scenarios(tmp_path, monkeypatch):
    from scripts.build_demo_cache import run_one, verified
    from src import db, scenarios
    from src.analysis import datastore

    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(config, "LLM_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setattr(config, "DATA_MODE", "real")
    monkeypatch.setattr(config, "IS_SYNTHETIC", False)
    monkeypatch.setattr(config, "PRICES_CSV", config.ROOT / "data/processed/prices.csv")
    copy = shutil.copyfile(config.ROOT / "data/market_lens.db", tmp_path / "copy.db")
    monkeypatch.setattr(db, "_DB_OVERRIDE", copy)
    datastore.reset_store()
    try:
        assert len(scenarios.load()) == 6
        for case in scenarios.load():
            result = run_one(case, "demo")
            assert verified(result)
            assert all(
                node.get("llm", {}).get("cached", True) for node in result["trace"]
            )
    finally:
        datastore.reset_store()


def test_monitor_reports_actual_trigger_and_preserves_old_cache(
    tmp_path, monkeypatch, capsys, quick
):
    path = tmp_path / "state.json"
    now = int(datetime.now(UTC).timestamp())
    path.write_text(json.dumps({"started": now - 2700, "checked": now - 1900}))
    monkeypatch.setattr(cli, "HISTORY", path)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:" + "x" * 30)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-123456789")
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    send = Mock()
    monkeypatch.setattr(cli.telegram, "send", send)

    def collect(*, backup_checked):
        backup_checked["NVDA"] = now
        return [], {"SEC NVDA": "HTTP 403", "Quotelinks NVDA": 0}

    monkeypatch.setattr(cli.sources, "collect", collect)
    assert cli.run("monitor") == 0
    text = capsys.readouterr().out
    assert "예약 실행 (schedule)" in text and "30분 이상" in text
    assert "SEC NVDA HTTP 403" in text and "Quotelinks NVDA 0" in text
    restored = History.model_validate_json(path.read_text())
    assert restored.started == now - 2700 and restored.backup_checked == {"NVDA": now}
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    old = path.read_bytes()
    assert cli.run("dry-run") == 0 and old == path.read_bytes()
    assert "변경 점검 (push)" in capsys.readouterr().out
    monkeypatch.setattr(
        cli.sources,
        "collect",
        Mock(
            return_value=([], {"SEC NVDA": "HTTP 403", "SEC TSLA": "보류(호출 제한)"})
        ),
    )
    assert cli.run("monitor") == 1 and old == path.read_bytes()
    send.assert_not_called()
