"""최종 점검에서 발견한 화면·저장 문제의 회귀 검사."""

import sqlite3
from types import SimpleNamespace

from streamlit.testing.v1 import AppTest

import config
from src import db, scenarios
from src.agents import graph
from src.agents.nodes import report_agent
from src.ui import dashboard


def test_demo_has_only_replayable_choices():
    def controls():
        from src.ui.market import controls
        controls("demo", object())

    app = AppTest.from_function(controls, default_timeout=15).run()
    assert not app.exception
    assert app.selectbox[0].options == [case["label"] for case in scenarios.load()]
    assert not any("잘못된 수치" in control.label for control in app.checkbox)


def test_news_navigation_resets_stale_filters_and_pages(monkeypatch):
    state = {"filter": "관심 없음", "story_page": 2}
    monkeypatch.setattr(dashboard.st, "session_state", state)
    dashboard.open_news()
    assert (state["filter"], state["story_page"], state["nav"]) == ("전체", 1, "테크·시장 브리핑")
    dashboard.open_news(key="some-news")
    assert (state["nav"], state["highlight_article"]) == ("테크·시장 브리핑", "some-news")
    dashboard.navigate("에이전트 모니터")
    assert state["nav"] == "더보기" and state["tool_page"] == "에이전트 모니터"


def test_historical_forecast_uses_previous_trading_close(synthetic_store):
    inp = scenarios.to_inputs(scenarios.by_id("nvda_remote_access"), synthetic_store)
    state = graph.initial_state(inp["news"], inp["ticker"], t0_hint=inp["t0_hint"])
    result = graph.run(state)
    assert result["report"]["saved"] is True
    before = synthetic_store.cal.before(result["query_event"]["t0"])
    row = db.query_one("SELECT base_date, base_close, base_spy FROM forecasts WHERE run_id=?", (state["run_id"],))
    assert tuple(row) == (
        before.strftime("%Y-%m-%d"), synthetic_store.wide.at[before, inp["ticker"]],
        synthetic_store.wide.at[before, config.MARKET],
    )


def test_forecast_save_failure_is_visible(synthetic_store, monkeypatch):
    def unavailable(*args, **kwargs):
        raise sqlite3.OperationalError("unavailable")

    state = {"query_event": {"t0": "2026-11-16", "ticker": "NVDA", "event_type": "export_control"},
             "forecast": {"lean": "중립", "confidence": "낮음"}}
    monkeypatch.setattr(report_agent.db, "execute", unavailable)
    assert report_agent._save_forecast(state, "example") is False


def test_unverified_report_citations_use_calculated_summary(synthetic_store, monkeypatch):
    def invalid_summary(*args, **kwargs):
        return SimpleNamespace(data={"headline": "시장 전망 [F9999]", "summary": "출처 [S9999]"},
                               cached=False, tokens=0, model="mock")

    monkeypatch.setattr(report_agent, "complete_json", invalid_summary)
    inp = scenarios.to_inputs(scenarios.by_id("nvda_remote_access"), synthetic_store)
    result = graph.run(graph.initial_state(inp["news"], inp["ticker"], t0_hint=inp["t0_hint"]))
    report = result["report"]
    assert "9999" not in report["headline"] + report["summary"]
    assert "유사 사건 [F" in report["summary"]
    assert "확인할 수 없는 인용" in result["trace"][-1]["message"]
