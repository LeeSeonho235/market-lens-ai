"""시연 시나리오(data/scenarios.json)를 그래프 입력으로 바꾼다."""
from __future__ import annotations

import json

import config
from src.agents.common import ACTION_KO, SURPRISE_KO


def load() -> list[dict]:
    data = json.loads(config.SCENARIOS_JSON.read_text(encoding="utf-8"))
    return data["scenarios"]


def by_id(sid: str) -> dict:
    for s in load():
        if s["id"] == sid:
            return s
    raise KeyError(sid)


def _auto_news(store, event_type: str, ticker: str) -> tuple[list[dict], str]:
    ev = store.events[store.events["event_type"] == event_type]
    if event_type == "earnings":
        ev = ev[ev["ticker"] == ticker]
    if ev.empty:
        raise ValueError(f"{event_type} 사건이 DB에 없습니다.")
    e = ev.sort_values("t0").iloc[-1]
    a = e["attrs"]
    if event_type == "fomc":
        summary = (f"Federal Reserve FOMC decision: federal funds target range "
                   f"{ACTION_KO.get(a.get('action'), '')} ({a.get('action')}) by {a.get('size_bp')}bp, "
                   f"upper bound {a.get('rate_before')}% -> {a.get('rate_after')}%.")
    else:
        summary = (f"{config.COMPANY_NAMES[ticker]} reported quarterly results. EPS surprise: "
                   f"{SURPRISE_KO.get(a.get('surprise_class'), 'unknown')} ({a.get('surprise_pct')}%).")
    return [{"title": e["title"], "summary": summary, "url": e["source_url"],
             "source": e["source_name"], "published_at": e["announced_date"]}], e["announced_date"]


def to_inputs(s: dict, store=None) -> dict:
    """{news, ticker, t0_hint, inject_error, scenario}"""
    if s.get("auto_latest"):
        if store is None:
            from src.analysis.datastore import get_store
            store = get_store()
        news, t0 = _auto_news(store, s["auto_latest"], s["ticker"])
        return {"news": news, "ticker": s["ticker"], "t0_hint": t0, "inject_error": False, "scenario": s["id"]}
    news = s.get("news") or by_id(s["news_from"])["news"]
    return {"news": news, "ticker": s["ticker"], "t0_hint": s.get("t0_hint"),
            "inject_error": bool(s.get("inject_error")), "scenario": s["id"]}
