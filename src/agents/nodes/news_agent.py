"""1) 뉴스 수집·분석 에이전트 (LLM): 사건 유형·종목·속성 분류 + 한국어 요약.

분류 결과를 사건 DB와 맞춰 본다. DB에 같은 사건이 있으면 T0·속성은 DB 값을 쓴다(데이터 > LLM).
"""
from __future__ import annotations

import pandas as pd

import config
from src.agents.common import TYPE_KO, attrs_ko, load_prompt
from src.agents.schemas import NewsAnalysis
from src.agents.state import trace_event
from src.analysis.datastore import get_store
from src.data.calendar import align_t0
from src.llm.usage import tool
from src.llm.client import complete_json, schema_hint

NODE = "news_agent"


def _news_block(items: list[dict]) -> str:
    lines = []
    for it in items:
        lines.append(f"{it['id']} | {it.get('published_at', '')[:10]} | {it.get('source', '')} | {it['title']}")
        if it.get("summary"):
            lines.append(f"   요약: {it['summary']}")
    return "\n".join(lines)


def _mock(items: list[dict], ticker: str) -> dict:
    text = " ".join((i["title"] + " " + i.get("summary", "")) for i in items).lower()
    attrs = {}
    if any(k in text for k in ("export", "entity list", "license", "수출", "bis", "remote access", "h200", "h20")):
        et = "export_control"
        ease = any(k in text for k in ("resume", "rescind", "rescission", "allow", "case-by-case", "완화", "approved"))
        attrs = {"direction": "ease" if ease else "tighten",
                 "scope": "remote_access" if "remote" in text else "chips"}
    elif any(k in text for k in ("fomc", "federal reserve", "rate", "금리", "기준금리")):
        et = "fomc"
        attrs = {"action": "cut" if ("cut" in text or "인하" in text) else "hike"}
    elif any(k in text for k in ("earnings", "eps", "실적", "quarter")):
        et = "earnings"
    else:
        et = "out_of_scope"
    return {
        "event_type": et, "tickers": [ticker] if et != "out_of_scope" else [],
        "attrs": attrs,
        "summary_ko": f"[MOCK 요약] {items[0]['title']} 관련 보도입니다. (개발용 가짜 LLM 응답)",
        "key_points": ["MOCK: 실제 LLM 연결 시 기사 핵심이 여기에 들어갑니다."],
        "source_ids": [i["id"] for i in items], "classification_confidence": "medium",
    }


def _query_date(state: dict) -> str | None:
    if state.get("query_t0_hint"):
        return state["query_t0_hint"]
    dates = sorted(i.get("published_at", "")[:10] for i in state.get("input_news", []) if i.get("published_at"))
    return dates[0] if dates else None


def _match_db_event(store, event_type: str, ticker: str, date_s: str | None) -> pd.Series | None:
    if not date_s:
        return None
    ev = store.events[store.events["event_type"] == event_type]
    if event_type == "earnings":
        ev = ev[ev["ticker"] == ticker]
    if ev.empty:
        return None
    # 전후 기사를 실제 발표로 오인하지 않도록 같은 발표일의 유일한 사건만 쓴다.
    same_day = ev[ev["announced_date"] == date_s]
    return same_day.iloc[0] if len(same_day) == 1 else None


def run(state: dict) -> dict:
    tool("기사 입력")
    items = state.get("input_news") or []
    ticker = state.get("target_ticker") or ""
    if not items:
        return {"status": "error", "error": "입력 뉴스가 없습니다.",
                "trace": [trace_event(NODE, "error", "입력 뉴스 없음")]}
    sources = {i["id"]: {k: i.get(k, "") for k in ("id", "title", "url", "source", "published_at", "summary")}
               for i in items}
    prompt = (
        f"[분석 대상 종목] {ticker or '지정 없음'}\n"
        f"[기사 목록]\n{_news_block(items)}\n\n"
        f"[출력 JSON 스키마]\n{schema_hint(NewsAnalysis)}"
    )
    res = complete_json("news", load_prompt("news"), prompt, NewsAnalysis, mode=state.get("mode", "live"),
                        mock_fn=lambda: _mock(items, ticker))
    na = res.data
    tickers = [t for t in na.get("tickers", []) if t in config.TICKERS]
    if ticker not in config.TICKERS:
        ticker = tickers[0] if tickers else ""
    et = na["event_type"]
    llm_meta = {"cached": res.cached, "tokens": res.tokens, "model": res.model}

    scenario = state.get("scenario", "")
    from_brief = scenario.startswith("briefing/")
    if from_brief and (et != scenario.split("/", 1)[1] or (et == "earnings" and ticker not in tickers)):
        return {"news_analysis": na, "sources": sources, "status": "withheld",
                "trace": [trace_event(NODE, "stop", "브리핑 사건과 금융 분류 또는 실적 발표 기업이 일치하지 않습니다.", llm=llm_meta)]}
    if et == "out_of_scope" or not ticker:
        msg = "현재 분석 범위(실적 발표·FOMC·반도체 수출 규제) 밖의 뉴스입니다." if et == "out_of_scope" \
            else "분석할 종목을 정하지 못했습니다."
        return {"news_analysis": na, "sources": sources, "status": "out_of_scope",
                "trace": [trace_event(NODE, "stop", msg, llm=llm_meta)]}

    tool("시장 DB · 발표일 대조")
    store = get_store()
    date_s = _query_date(state)
    match = _match_db_event(store, et, ticker, date_s)
    if from_brief and match is not None and et == "export_control":
        # 같은 날 여러 규제가 있을 수 있다. 다른 기사에 DB의 속성을 덧씌우지 않는다.
        if not match["source_url"] or match["source_url"] != items[0].get("url"):
            match = None
    if match is not None:
        q = {"event_type": et, "ticker": ticker, "attrs": match["attrs"], "t0": match["t0"],
             "description": match["description"], "event_id": match["event_id"], "title": match["title"],
             "announced_date": match["announced_date"], "session": match["session"],
             "time_known": int(match["time_known"]), "source_url": match["source_url"],
             "from_db": True}
        how = f"사건 DB와 일치({match['event_id']}) → T0·속성은 DB 값 사용"
    else:
        attrs = {k: v for k, v in (na.get("attrs") or {}).items() if v not in (None, "unknown")}
        if et == "export_control":
            attrs.setdefault("affected_tickers", ["NVDA", "AMD"])
            attrs.setdefault("named_tickers", [])
        t0, flags = align_t0(date_s or store.cal.last(), "unknown", store.cal)
        t0_s = (t0 or store.cal.last() + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        q = {"event_type": et, "ticker": ticker, "attrs": attrs, "t0": t0_s,
             "description": " ".join(i["title"] for i in items), "event_id": None,
             "title": items[0]["title"], "announced_date": date_s or "", "session": "unknown",
             "time_known": 0, "source_url": items[0].get("url", ""), "from_db": False}
        how = "사건 DB에 없음 → 기사 날짜·LLM 분류 속성 사용"
    if from_brief:
        from src.analysis.similarity import PRIMARY
        if q["attrs"].get(PRIMARY[et]) in (None, "", "unknown"):
            return {"news_analysis": na, "sources": sources, "status": "withheld",
                    "trace": [trace_event(NODE, "stop", "발표의 방향 또는 실적 비교 근거가 부족합니다.", llm=llm_meta)]}
    msg = (f"{TYPE_KO[et]} · {ticker} · T0 {q['t0']} · {attrs_ko(et, q['attrs'])}. {how}")
    return {"news_analysis": na, "sources": sources, "query_event": q, "status": "ok",
            "trace": [trace_event(NODE, "done", msg, llm=llm_meta)]}
