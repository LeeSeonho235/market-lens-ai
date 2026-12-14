"""LangGraph 상태 그래프: 5개 에이전트 + 검증 후 재분석 루프.

START → news_agent ─(범위 밖)→ END
                  └→ history_agent → forecast_agent → critic_agent
critic_agent ─ expand_search  → history_agent
             ├ revise_forecast → forecast_agent
             └ pass            → report_agent → END
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from langgraph.config import get_stream_writer
from src.llm import usage
from datetime import datetime
from functools import lru_cache
from typing import Iterator

from langgraph.graph import END, START, StateGraph

import config
from src import db
from src.llm.client import CacheMiss, LLMError
from src.agents.nodes import critic_agent, forecast_agent, history_agent, news_agent, report_agent
from src.agents.state import LensState, trace_event


def _route_after_news(state: dict) -> str:
    return "history_agent" if state.get("status") == "ok" else END


def _safe(node_name: str, fn):
    """노드 예외를 상태에 기록하고 그래프를 끝낸다(화면에 오류를 그대로 보여주기 위해)."""
    def checked(state):
        try:
            return fn(state)
        except Exception as e:  # noqa: BLE001
            if isinstance(e, (LLMError, CacheMiss)):
                reason = str(e)
            elif isinstance(e, (OSError, sqlite3.Error)):
                reason = "로컬 저장소 오류입니다. 디스크 공간과 DB 권한을 확인하세요."
            else:
                reason = "처리 중 오류가 발생했습니다. 입력과 설정을 확인하세요."
            message = f"{type(e).__name__} · {reason}"
            return {"status": "error", "error": f"{node_name} · {message}",
                    "critique": {"verdict": "error", "issues": []},
                    "trace": [trace_event(node_name, "error", message)]}
    def wrapped(state):
        get_stream_writer()({"start":node_name})
        start=time.perf_counter()
        with usage.measure() as meter:
            update=checked(state)
        usage.finish(meter)
        following=next_stage(node_name,{**state,**update})
        for ev in update["trace"]:
            ev.update(elapsed_ms=round((time.perf_counter()-start)*1000,2),usage=meter,
                next_node=following,decision=decision(node_name,following,ev))
        return update
    return wrapped


def decision(node,following,event):
    if event["status"]=="error":
        return "처리 오류 · 실행 종료"
    if not following:
        return "검증 통과 · 보고서 생성" if node=="report_agent" and event["status"]=="done" else "분석 조건 미충족 · 발행 중단"
    if node=="critic_agent":
        return {"forecast_agent":"검증 위반 · 전망 재작성","history_agent":"미래 정보 또는 표본 문제 · 재검색","report_agent":"검증 통과 · 보고서 작성"}[following]
    return {"news_agent":"지원 사건 식별 · 과거 표본 검색","history_agent":"근거 집계 완료 · 조건부 전망 요청","forecast_agent":"전망 수신 · 수치와 인용 검증"}[node]


def _route_after_critic(state: dict) -> str:
    if state.get("status") in ("error", "withheld"):
        return END
    return critic_agent.route(state)


def _guard(next_node: str):
    def r(state: dict) -> str:
        return END if state.get("status") in ("error", "withheld") else next_node
    return r


def next_stage(node: str, state: dict) -> str | None:
    """노드 완료 직후 다음 실행 단계를 UI에 표시한다."""
    if state.get("status") != "ok":
        return None
    if node == "critic_agent":
        return critic_agent.route(state)
    return {"news_agent": "history_agent", "history_agent": "forecast_agent",
            "forecast_agent": "critic_agent"}.get(node)


@lru_cache(maxsize=1)
def build_graph():
    g = StateGraph(LensState)
    g.add_node("news_agent", _safe("news_agent", news_agent.run))
    g.add_node("history_agent", _safe("history_agent", history_agent.run))
    g.add_node("forecast_agent", _safe("forecast_agent", forecast_agent.run))
    g.add_node("critic_agent", _safe("critic_agent", critic_agent.run))
    g.add_node("report_agent", _safe("report_agent", report_agent.run))
    g.add_edge(START, "news_agent")
    g.add_conditional_edges("news_agent", _route_after_news, {"history_agent": "history_agent", END: END})
    g.add_conditional_edges("history_agent", _guard("forecast_agent"), {"forecast_agent": "forecast_agent", END: END})
    g.add_conditional_edges("forecast_agent", _guard("critic_agent"), {"critic_agent": "critic_agent", END: END})
    g.add_conditional_edges("critic_agent", _route_after_critic,
                            {"history_agent": "history_agent", "forecast_agent": "forecast_agent",
                             "report_agent": "report_agent", END: END})
    g.add_edge("report_agent", END)
    return g.compile()


def initial_state(news_items: list[dict], ticker: str, mode: str = "live", scenario: str = "",
                  t0_hint: str | None = None, inject_error: bool = False) -> dict:
    items = []
    for i, it in enumerate(news_items, start=1):
        items.append({"id": f"S{i}", "title": it.get("title", "").strip(), "summary": it.get("summary", ""),
                      "url": it.get("url", ""), "source": it.get("source", ""),
                      "published_at": it.get("published_at", "")})
    return {"run_id": uuid.uuid4().hex[:12], "mode": mode, "scenario": scenario, "input_news": items,
            "target_ticker": ticker, "query_t0_hint": t0_hint or "", "inject_error": inject_error,
            "expansion_level": 0, "retries": {"forecast": 0, "search": 0}, "trace": []}


def stream(state: dict, on_start=None) -> Iterator[tuple[str, dict, dict]]:
    """(노드 이름, 노드가 돌려준 값, 누적 상태)를 순서대로 내보낸다."""
    graph = build_graph()
    acc = dict(state)
    for kind,chunk in graph.stream(state, stream_mode=["custom","updates"], config={"recursion_limit": 30}):
        if kind=="custom":
            if on_start is not None:
                on_start(chunk["start"],acc)
            continue
        for node, upd in chunk.items():
            upd = upd or {}
            for k, v in upd.items():
                acc[k] = (acc.get(k) or []) + v if k == "trace" else v
            yield node, upd, acc


def run(state: dict) -> dict:
    final = dict(state)
    for _, _, acc in stream(state):
        final = acc
    save_run(final)
    return final


def save_run(final: dict) -> None:
    try:
        db.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?)",
                   (final.get("run_id"), datetime.now().isoformat(timespec="seconds"), final.get("mode"),
                    final.get("scenario", ""), json.dumps(final, ensure_ascii=False, default=str)))
    except Exception:
        pass


def mermaid() -> str:
    try:
        return build_graph().get_graph().draw_mermaid()
    except Exception:
        return ""


DOT = """digraph G {
  rankdir=LR; bgcolor="transparent";
  node [shape=box, style="rounded,filled", fillcolor="#1f2937", color="#2dd4bf", fontcolor="#e5e7eb", fontname="Helvetica"];
  edge [color="#9ca3af", fontcolor="#9ca3af", fontname="Helvetica", fontsize=10];
  start [label="뉴스 입력", shape=oval, fillcolor="#111827"];
  news [label="① 뉴스 수집·분석\\n(LLM)"];
  hist [label="② 과거 사건 분석\\n(코드: 검색·CAR)"];
  fc [label="③ 전망 분석\\n(LLM, Fact ID만)"];
  critic [label="④ 검증·악마의 변호인\\n(C1~C9 + LLM 반론)", color="#f59e0b"];
  rep [label="⑤ 보고서 생성"];
  end [label="보고서", shape=oval, fillcolor="#111827"];
  start -> news; news -> hist; hist -> fc; fc -> critic;
  critic -> rep [label="통과"];
  critic -> fc [label="재작성(C1~C7)", style=dashed, color="#f59e0b"];
  critic -> hist [label="재검색(C8·C9)", style=dashed, color="#f59e0b"];
  news -> end [label="범위 밖", style=dotted];
  rep -> end;
}"""
