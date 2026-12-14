"""LangGraph 상태 정의.

값은 모두 JSON으로 직렬화 가능한 기본 타입(dict/list/str/float)으로 둔다.
trace만 누적(reducer=operator.add), 나머지는 노드가 돌려준 값으로 교체된다.
"""
from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


class LensState(TypedDict, total=False):
    run_id: str
    mode: str                      # demo | live
    scenario: str
    input_news: list[dict]         # [{id:S1, title, summary, url, source, published_at}]
    target_ticker: str
    query_t0_hint: str             # 시나리오가 지정한 발표일(없으면 기사 시각으로)
    inject_error: bool

    news_analysis: dict
    query_event: dict              # {event_type, ticker, attrs, t0, description, event_id, title}
    similar: list[dict]
    expansion_level: int
    expansion_log: list[dict]
    stats: dict                    # {h1:{agg}, h5:{...}, h20:{...}, code_label, base_lean, ...}
    facts: dict
    sources: dict
    counterexamples: list[dict]
    forecast: dict
    forecast_history: list[dict]
    critique: dict
    retries: dict
    unresolved: list[dict]
    report: dict
    actual_outcome: dict           # 사후 확인(전망 에이전트에게는 보여주지 않음)

    trace: Annotated[list[dict], operator.add]
    status: str                    # ok | out_of_scope | withheld | error
    error: str


def trace_event(node: str, status: str, message: str, **extra: Any) -> dict:
    """화면 타임라인용 기록. 시각은 넣지 않는다(재생 시 결과가 같도록)."""
    ev = {"node": node, "status": status, "message": message}
    ev.update(extra)
    return ev


NODE_LABELS = {
    "news_agent": "뉴스 수집·분석",
    "history_agent": "과거 사건 분석",
    "forecast_agent": "전망 분석",
    "critic_agent": "검증(악마의 변호인)",
    "report_agent": "보고서 생성",
}
