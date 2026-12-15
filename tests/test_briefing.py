"""실제 계정·사용자 파일과 분리한 브리핑 회귀 검사."""


import pytest

import config
from src import db, scenarios
from src.agents import graph
from src.briefing import feeds, impact, pipeline, sectors, storage
from src.briefing.storage import SAMPLE, Profile


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    return tmp_path


def test_profile_and_feedback(local):
    batch = pipeline.examples()
    other = Profile(tickers=["TSLA"], sectors=["금융"])
    storage.save_profile(other)
    assert storage.load_profile() == other
    cards = pipeline.build(batch, other).cards
    chosen = pipeline.filtered(cards, "관심 뉴스", {})
    assert chosen and any("TSLA" in c["links"] for c in chosen)
    key = chosen[0]["key"]
    storage.mark(key, "read")
    assert chosen[0] not in pipeline.filtered(cards, "읽지 않음", storage.feedback())
    storage.mark(key, "hidden")
    assert chosen[0] not in pipeline.filtered(cards, "전체", storage.feedback())
    assert pipeline.filtered(cards, "관심 없음", storage.feedback()) == chosen[:1]
    storage.mark(key, None)
    assert not storage.feedback()
    assert not sectors.matches("example applepie", ["Apple"])


@pytest.mark.parametrize(
    "title",
    [
        "Gemini AI quota and pricing changes",
        "Tesla unveils a humanoid robot",
        "NVIDIA earnings preview",
        "NVIDIA expected to report earnings tomorrow",
        "US to consider export controls on rice",
        "Federal Reserve official discusses inflation",
        "Smart factory 3DGS digital twin software released",
    ],
)
def test_no_forced_ticker(title):
    card = impact.assess({"title": title}, SAMPLE)
    assert not card or not card["targets"]


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("NVIDIA reports quarterly results", "earnings"),
        ("Federal Reserve cuts interest rates", "fomc"),
        ("US tightens AI chip export controls", "export_control"),
    ],
)
def test_real_announcement_rules(title, expected):
    card = impact.assess({"title": title}, SAMPLE)
    assert card["event"] == expected and "NVDA" in card["targets"]
    package = impact.assess({"title": title, "package": "Streamlit"}, SAMPLE)
    assert not package or not package["targets"]


def test_dedup_and_cache_on_failure(local, monkeypatch):
    original = {
        "title": "Gemini API pricing",
        "source": "a",
        "provider": "gdelt",
        "url": "https://a.example/article",
        "published_at_utc": "",
    }
    rows = [
        original,
        dict(original, url="https://b.example/other", title="Gemini API pricing!"),
        dict(original, url="javascript:void(0)", title="bad"),
        dict(original, url="https://a.example/article?utm_medium=RSS", title="Different title"),
    ]
    calls = []

    def poll():
        calls.append(1)
        if len(calls) > 1:
            raise TimeoutError("private-value")
        return rows

    monkeypatch.setattr(
        feeds,
        "sources",
        lambda: {"A": poll, "B": lambda: [dict(original, title="Robots", url="https://c.example/")]},
    )
    assert feeds.refresh(now=1000) == 2
    assert feeds.refresh(now=1001, manual=True) == 0
    assert feeds.refresh(now=1500) == 0
    assert len(feeds.articles(storage.feeds())) == 2
    assert feeds.refresh(now=1600) == 2
    cache = storage.feeds()
    assert cache["A"]["succeeded"] == 1000
    assert cache["A"]["status"].startswith("실패") and "private-value" not in str(cache)
    assert cache["B"]["status"].startswith("성공")
    assert len(feeds.articles(cache)) == 2
    assert len(calls) == 2


def test_gdelt_seen_not_published(monkeypatch):
    monkeypatch.setattr(
        feeds.news, "fetch_gdelt", lambda *a, **kw: [{"published_at_utc": "2026-12-14T10:00:00Z"}]
    )
    (row,) = feeds.gdelt()
    assert row["seen_at_utc"] and not row["published_at_utc"]


def test_rss_and_atom_only_store_metadata():
    for content in (
        b"<rss><channel><item><title>A</title><link>https://developers.googleblog.com/a/</link><description>private</description></item></channel></rss>",
        b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>A</title><link href="https://developers.googleblog.com/a/"/><content>private</content></entry></feed>',
    ):
        (item,) = feeds.parse_feed(content)
        assert item["title"] == "A" and "private" not in str(item)
    with pytest.raises(ValueError):
        feeds.parse_feed(b"<!DOCTYPE x><rss/>")


def test_briefing_to_finance_and_guard(synthetic_store):
    inp = scenarios.to_inputs(scenarios.by_id("nvda_remote_access"), synthetic_store)

    def run(kind, date):
        return graph.run(graph.initial_state(inp["news"], "NVDA", t0_hint=date, scenario="briefing/" + kind))

    result = run("export_control", inp["t0_hint"])
    assert result["status"] == "ok" and result["report"]
    for res in [run("earnings", inp["t0_hint"]), run("export_control", "2016-01-04")]:
        assert res["status"] == "withheld" and not res.get("forecast")
        assert not db.query_one("SELECT 1 FROM forecasts WHERE run_id=?", (res["run_id"],))


def test_context_without_announcement_does_not_enable_analysis():
    card = impact.assess({"title": "Debate about US chip export restrictions"}, SAMPLE)
    assert not card["targets"]


def test_cache_handles_empty_response(local, monkeypatch):
    item = {"title": "Gemini pricing", "provider": "google", "url": "https://example.org/"}
    monkeypatch.setattr(feeds, "sources", lambda: {"good": lambda: [item]})
    feeds.refresh(now=1000)
    monkeypatch.setattr(feeds, "sources", lambda: {"good": list})
    feeds.refresh(now=1600)
    cached = storage.feeds()["good"]
    assert cached["succeeded"] == 1000 and cached["items"][0]["title"] == item["title"]
    assert cached["status"].startswith("0건")
