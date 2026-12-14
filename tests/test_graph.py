"""mock LLM + 합성 데이터로 5노드 그래프를 끝까지 돌린다."""
import pytest

from src import db
from src import scenarios as SC
from src.agents import graph as G
from src.analysis.backtest import run as bt_run, summarize


def run_sc(store, sid, mode="live"):
    inp = SC.to_inputs(SC.by_id(sid), store)
    st = G.initial_state(inp["news"], inp["ticker"], mode=mode, scenario=sid, t0_hint=inp["t0_hint"],
                         inject_error=inp["inject_error"])
    return G.run(st)


def nodes(out):
    return [t["node"] for t in out["trace"]]


def test_main_scenario_passes(synthetic_store):
    out = run_sc(synthetic_store, "nvda_remote_access")
    assert out["status"] == "ok"
    assert nodes(out) == ["news_agent", "history_agent", "forecast_agent", "critic_agent", "report_agent"]
    assert out["query_event"]["event_id"] == "XC-2026-11-16"
    assert out["critique"]["verdict"] == "pass" and not out["unresolved"]


def test_injected_error_triggers_rewrite(synthetic_store):
    out = run_sc(synthetic_store, "nvda_remote_access_inject")
    assert nodes(out).count("forecast_agent") == 2
    first_critic = next(t for t in out["trace"] if t["node"] == "critic_agent")
    assert "C1" in first_critic["badges"]
    assert out["critique"]["verdict"] == "pass"


def test_msft_shows_search_expansion(synthetic_store):
    out = run_sc(synthetic_store, "msft_remote_access")
    h = next(t for t in out["trace"] if t["node"] == "history_agent")
    assert "검색 확장" in h["badges"]
    assert out["expansion_level"] == 2


def test_demo_mode_replays_from_cache(synthetic_store):
    run_sc(synthetic_store, "nvda_h200_ease", mode="live")
    out = run_sc(synthetic_store, "nvda_h200_ease", mode="demo")
    assert out["status"] == "ok"
    assert all((t.get("llm") or {}).get("cached", True) for t in out["trace"])


def test_demo_mode_cache_miss_is_reported(synthetic_store):
    db.execute("DELETE FROM llm_cache")
    out = run_sc(synthetic_store, "fomc_latest", mode="demo")
    assert out["status"] == "error" and "데모 캐시" in out["error"]


def test_out_of_scope_stops(synthetic_store):
    st = G.initial_state([{"title": "Celebrity chef opens new restaurant", "published_at": "2026-12-01"}],
                         "AAPL", mode="live")
    out = G.run(st)
    assert out["status"] == "out_of_scope"
    assert nodes(out) == ["news_agent"]


def test_report_html_renders(synthetic_store):
    from src.report.render import render
    out = run_sc(synthetic_store, "nvda_remote_access")
    html = render(out)
    for sec in ["1. 한 줄 요약", "9. 계산 근거", "11. 면책", 'id="fact-F1"']:
        assert sec in html


def test_backtest_runs(synthetic_store):
    pred = bt_run(synthetic_store)
    summ = summarize(pred)
    assert len(pred) > 100
    assert set(summ["구분"]) >= {"전체", "earnings", "fomc", "export_control"}
    assert pytest.approx(0.5) == summ.iloc[0]["기준: 무작위"]
