"""실제 계정·사용자 파일과 분리한 브리핑 회귀 검사."""

import io
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

import config
from src import db, scenarios
from src.agents import graph
from src.briefing import feeds, impact, project, storage
from src.briefing.storage import SAMPLE, Profile


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    return tmp_path


def archive(files):
    buf = io.BytesIO()
    with ZipFile(buf, "w") as zipfile:
        for path, text in files.items():
            zipfile.writestr(path, text)
    return buf.getvalue()


def test_profile_and_feedback(local):
    batch = impact.samples()
    assert impact.rank(batch, Profile()) == []
    cards = impact.rank(batch, SAMPLE)
    assert cards[0]["priority"] == "P0" and cards[0]["tools"] == ["Gemini"]
    assert cards[0]["projects"] == ["MARKET LENS AI"]
    assert not any("iPhone" in r["title"] for r in cards)
    assert [r["targets"] for r in cards if r["targets"]] == [["NVDA"]]
    other = Profile(tickers=["AAPL"])
    storage.save_profile(other)
    assert storage.load_profile() == other
    (single,) = impact.rank(batch, other)
    assert "iPhone" in single["title"]
    storage.mark(single["key"], "read")
    assert not impact.rank(batch, other, storage.feedback())
    assert impact.rank(batch, other, storage.feedback(), view="all")
    storage.mark(single["key"], "hidden")
    assert not impact.rank(batch, other, storage.feedback(), view="all")
    assert impact.rank(batch, other, storage.feedback(), view="hidden")
    storage.mark(single["key"], None)
    assert not storage.feedback()


def test_interest_is_not_confirmation():
    item = {"title": "Gemini API 지원 종료"}
    assert impact.assess(item, Profile(research=["Gemini"]))["priority"] == "P2"
    assert impact.assess(item, Profile(tools=["Gemini"]))["priority"] == "P0"
    assert impact.assess(item, Profile(tools=["Gem"]))["priority"] == "P3"
    assert not impact.matches("example applepie", ["Apple"])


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
    assert not impact.assess({"title": title}, SAMPLE)["targets"]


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
    assert not impact.assess({"title": title, "package": "Streamlit"}, SAMPLE)["targets"]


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


def test_official_release(monkeypatch):
    response = SimpleNamespace(
        raise_for_status=lambda: None,
        json=lambda: {
            "html_url": "https://github.com/langchain-ai/langgraph/releases/tag/1.2.3",
            "tag_name": "1.2.3",
            "published_at": "2026-12-11T00:00:00Z",
            "body": "* improve docs\n* deprecate endpoint",
        },
    )
    monkeypatch.setattr(feeds.requests, "get", lambda *a, **k: response)
    item = feeds.release("LangGraph")
    assert item["summary"] == "deprecate endpoint"
    assert impact.assess(item, SAMPLE)["priority"] == "P0"


def test_local_only_static_analysis(tmp_path):
    target = tmp_path / "executed.txt"
    inv = project.scan(
        archive(
            {
                "requirements-lock.txt": "langgraph==1.3.3",
                "requirements.txt": "langgraph>=1",
                "pyproject.toml": '[project]\ndependencies=["pydantic>=2"]',
                "package.json": '{"dependencies":{"react":"18.2.0"}}',
                "README.md": "LangGraph",
                "src/a.py": f"from langgraph.graph import StateGraph as SG\nSG()\nopen({str(target)!r}, 'w')",
                "../outside.py": "import secrets",
                "src/bad.py": "def invalid",
            }
        )
    )
    assert not target.exists() and "secrets" not in inv.packages and inv.skipped == 1
    assert inv.packages["react"].pinned == "18.2.0" and "pydantic" in inv.packages
    item = {"title": "LangGraph <1.0.0 StateGraph 지원 종료"}
    result = inv.match(item)
    assert result["calls"] == ["StateGraph() · src/a.py:2"] and result["readme"]
    assert not result["installed"] and result["affected"] is False
    assert impact.rank([item], SAMPLE, inventory=inv)[0]["priority"] == "P2"
    assert inv.match({"title": "LangGraph >=1.0.0,<2.0.0 지원 종료"})["affected"] is True
    assert inv.match({"title": "LangGraph 2.0.0 release"})["affected"] is None


def test_minimum_llm_payload(monkeypatch):
    profile = Profile(projects={"secret-project": ["Gemini"]}, tools=["Gemini", "private-tool"])
    card = impact.assess({"title": "Gemini API 지원 종료", "provider": "google"}, profile)

    def intercept(task, system, prompt, schema, **options):
        assert task == "personal_impact" and options["max_attempts"] == 1
        assert "secret-project" not in prompt and "private-tool" not in prompt
        assert "project_match" in prompt
        return SimpleNamespace(data={"summary_ko": "ok"})

    monkeypatch.setattr(impact, "complete_json", intercept)
    assert impact.analyze(card)["summary_ko"] == "ok"
    with pytest.raises(ValueError):
        impact.analyze(dict(card, priority="P2"))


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
