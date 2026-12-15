"""외부 요청 및 실사용 DB 없이 웹 피드와 두 시간 집계를 재현한다."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

import config
from src.briefing import feeds, sectors, storage, trends
from src.data import news

NOW = 1_800_000_000
POLLS = (("A", NOW - 3660), ("A", NOW - 15))


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)


def article(title, seconds=90, **extra):
    return {
        "title": title,
        "published_at_utc": feeds.utc(NOW - seconds),
        "url": "https://news.example/" + str(seconds),
        "provider": "wire",
        "source": "A",
        **extra,
    }


def test_existing_profile_ignores_retired_keys_in_memory(local):
    raw = json.dumps({"tickers": ["TSLA"], "sectors": ["금융", "AI", "클라우드"], "projects": "legacy", "tools": ["x"]})
    with storage.local_db() as con:
        con.execute("INSERT INTO profile VALUES(1,?)", (raw,))
    profile = storage.load_profile()
    assert profile.tickers == ["TSLA"] and profile.sectors == ["금융", "AI·클라우드"]
    assert "projects" not in profile.model_dump() and "tools" not in profile.model_dump()
    with storage.local_db() as con:
        assert con.execute("SELECT value FROM profile WHERE id=1").fetchone()[0] == raw


def test_concurrent_polling_and_rolling_articles(local, monkeypatch):
    rows = [article("First issue", 100)]
    calls = []

    def load():
        calls.append(True)
        return rows

    monkeypatch.setattr(feeds, "sources", lambda: {"A": load})
    with ThreadPoolExecutor(max_workers=3) as pool:
        attempts = list(pool.map(lambda _: feeds.refresh(now=NOW), range(3)))
    assert sum(attempts) == len(calls) == 1
    rows[:] = [article("Second issue", -3600)]
    assert feeds.refresh(now=NOW + 3600) == 1
    assert len(feeds.articles(storage.feeds())) == 2
    assert set(storage.recent_polls(NOW + 3600)) == {("A", NOW), ("A", NOW + 3600)}
    rows[:] = [article("Third issue", -7200)]
    feeds.refresh(now=NOW + 7200)
    assert {r["title"] for r in feeds.articles(storage.feeds())} == {"Second issue", "Third issue"}
    assert ("A", NOW) not in storage.recent_polls(NOW + 7200)


def test_empty_success_and_late_failure_do_not_invent_observations(local):
    assert storage.reserve("A", NOW - 4000, 600)
    storage.finish("A", NOW - 4000, "0건", [])
    assert storage.reserve("A", NOW - 900, 600)
    assert storage.reserve("A", NOW - 100, 600)
    storage.finish("A", NOW - 900, "늦은 성공", [article("late")])
    storage.finish("A", NOW - 100, "실패")
    cache = storage.feeds()
    polls = storage.recent_polls(NOW)
    assert polls == [("A", NOW - 4000)]
    report = trends.summarize([], NOW, polls=polls, cache=cache)
    assert not report.comparable and report.stale and report.failures == 1
    assert not report.leaders and report.total == 0


@pytest.mark.parametrize("polls", [(), POLLS[:1], POLLS[1:], (POLLS[0], ("B", NOW)), (*POLLS, ("B", NOW))])
def test_missing_observation_never_claims_a_change(polls, monkeypatch):
    monkeypatch.setattr(sectors, "classify", lambda _: ["금융"])
    report = trends.summarize([article("FOMC"), article("Fed", 4100)], NOW, polls=polls)
    assert not report.comparable
    assert report.leaders[0].change is None and report.leaders[0].label == ""


def test_windows_frequency_sort_and_freshness(monkeypatch):
    monkeypatch.setattr(sectors, "classify", lambda row: row["themes"])
    monkeypatch.setattr(sectors, "same_event", lambda a, b: a["title"] == b["title"])
    items = [
        article("chips", 60, themes=["반도체", "반도체"]),
        article("power", 120, themes=["전력·에너지", "반도체"]),
        article("wheat", 3000, themes=["식품·음료"]),
        article("rice", 1500, themes=["식품·음료"]),
        article("pasta", 500, themes=["식품·음료"]),
        article("harvest", 3600, themes=["식품·음료"]),
        article("too early", 7200, themes=["반도체"]),
        article("future", -1, themes=["반도체"]),
        article("missing timestamp", 10, published_at_utc="", themes=["반도체"]),
        article("example", 10, provider="example", themes=["반도체"]),
        article("GDELT", 30, published_at_utc="", seen_at_utc=feeds.utc(NOW - 30), themes=["금융"]),
    ]
    report = trends.summarize(items, NOW, polls=POLLS)
    assert report.total == 6
    assert [(t.sector, t.count, t.label) for t in report.leaders] == [
        ("식품·음료", 3, "↑2"), ("반도체", 2, "신규"), ("금융", 1, "↑1"), ("전력·에너지", 1, "↑1")
    ]
    assert not report.stale and report.updated == NOW - 15
    assert trends.summarize([], NOW, polls=(("A", NOW - 1200),)).stale
    assert not trends.summarize([], NOW, polls=(("A", NOW - 1199),)).stale
    assert not trends.summarize(items[:3], NOW, demo=True).leaders


def test_reprint_across_boundary_not_a_new_event(monkeypatch):
    monkeypatch.setattr(sectors, "classify", lambda _: ["반도체"])
    original = article("NVIDIA reports quarterly results", 3700)
    copy = article(original["title"], 3500, source="Another wire")
    fresh = article("AMD announces new chip factory", 10)
    report = trends.summarize([copy, fresh, original], NOW, polls=POLLS)
    (entry,) = report.leaders
    assert entry.keys == (news.identity(fresh),)
    assert entry.previous == entry.count == 1 and entry.label == "±0"


def test_demo_events_do_not_enter_web_cache_results():
    event = article("Example", provider="example")
    cache = {"feed": {"items": [event, article("Demo", synthetic=True), article("Stock")]}}
    assert [item["title"] for item in feeds.articles(cache)] == ["Stock"]


def test_source_change_and_near_identical_announcements(local, monkeypatch):
    for name in ("current", "retired"):
        storage.reserve(name, NOW, 600)
        storage.finish(name, NOW, "성공", [
            article("AMD announces record quarterly earnings for the third quarter", 140),
            article("AMD announces record quarterly earnings for the third quarter!", 100),
            article("NVIDIA announces record quarterly earnings for the third quarter", 110),
            article("AMD announces record quarterly earnings for the third quarter", 90, source="B"),
        ])
    monkeypatch.setattr(feeds, "sources", lambda: {"current": list})
    cache = feeds.active_cache()
    assert set(cache) == {"current"} and "retired" in storage.feeds()
    items = feeds.articles(cache)
    assert len(items) == 3  # 같은 발행처·같은 제목 1건만 제거. 다른 회사와 타사 보도는 유지.
    report = trends.summarize(items, NOW, polls=POLLS)
    assert report.total == 2  # 동일 사건의 다른 매체 보도는 트렌드에서만 한 번으로 묶인다.


def test_live_fragment_selects_the_displayed_event_without_repolling(local, monkeypatch):
    import time
    from streamlit.testing.v1 import AppTest

    calls = []
    item = article("US Fed cuts rates", published_at_utc=feeds.utc(time.time() - 300))

    def fixture_provider():
        calls.append(1)
        return [item]

    monkeypatch.setattr(feeds, "sources", lambda: {"sim": fixture_provider})
    app = AppTest.from_string(
        "from src.ui import trend_bar\ntrend_bar.show([], demo=False)", default_timeout=20
    ).run()
    assert not app.exception and app.button[0].label == "금융 1건"
    app.button[0].click().run()
    assert not app.exception and len(calls) == 1
    assert app.session_state["next_tab"] == "테크·시장 브리핑"
    assert app.session_state["trend_keys"] == {news.identity(item)}
