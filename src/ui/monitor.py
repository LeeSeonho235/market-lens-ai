"""LangGraph의 시작 신호와 완료 업데이트만 사용한다."""

from html import escape

import streamlit as st

from src.llm.usage import totals
from src.ui.dashboard import html, metrics, navigate

NODES = {
    "news_agent": "뉴스 분류",
    "history_agent": "과거 사건",
    "forecast_agent": "전망 작성",
    "critic_agent": "검증·반론",
    "report_agent": "보고서",
}
STATUS = {
    "done": "완료",
    "stop": "보류",
    "error": "오류",
    "retry": "재검토",
    "active": "실행 중",
    "idle": "대기",
    "skip": "미실행",
}


def timeline(trace, current=None, finished=False):
    graph = ""
    for i, (node, name) in enumerate(NODES.items(), 1):
        entries = [e for e in trace if e["node"] == node]
        state = (
            "active"
            if current == node
            else entries[-1]["status"]
            if entries
            else "skip"
            if finished
            else "idle"
        )
        suffix = f" · {len(entries)}회" if entries else ""
        graph += f'<div class="step {state}"><span class="caps">{i:02d} {"→" if i < 5 else ""}</span><strong>{name}</strong><small>{STATUS[state]}{suffix}</small></div>'
    rows = ""
    for i, event in enumerate(trace, 1):
        upto = event["usage"]
        name = NODES[event["node"]]
        tools = " · ".join(upto["tools"])
        if upto.get("provider"):
            tools += f" · {upto['provider']} / {upto['model']}"
        if upto["cache_hits"]:
            tools += " · 캐시 적중"
        if upto["calls"]:
            tools += f" · API {upto['calls']}회"
        tone = "amber" if event["status"] != "done" else "green"
        next_text = ("↶ " if event["status"] == "retry" else "") + event["decision"]
        rows += f'''<div class="lane"><span class="caps">{i:02d}</span><div><b>{name}</b><small class="{tone}">{STATUS[event["status"]]}</small></div>
        <div>{escape(event["message"])}<small>{escape(tools)}</small><small class="{tone}">{escape(next_text)}</small></div>
        <div style="text-align:right">{event["elapsed_ms"]:,.1f} ms</div></div>'''
    if current:
        rows += f'<div class="row green">{NODES[current]} 실행 중</div>'
    return f'<div class="lens"><div class="steps">{graph}</div><div style="margin-top:16px" class="board"><span class="section">실행 타임라인</span>{rows}</div></div>'


def cost(usage):
    if not usage["calls"]:
        return "외부 요청 없음 · 0 USD"
    est = usage["estimated_usd"]
    return (
        f"단가 기준 추정 {est:.6f} USD"
        if est is not None
        else "요금 미확인 · 공급자 청구 내역 확인 필요"
    )


def show(res, edition):
    if res:
        trace = res["trace"]
        total = totals([e["usage"] for e in trace])
        elapsed = sum(e["elapsed_ms"] for e in trace)
        retried = res["retries"]
        status = {
            "ok": "완료",
            "error": "실패",
            "withheld": "발행 보류",
            "out_of_scope": "범위 밖",
        }[res["status"]]
        html(
            f'<div class="line"><span class="section">{escape(res["target_ticker"])}　에이전트 실행 기록</span><small>{status} · {res["run_id"]}</small></div>'
        )
        metrics(
            [
                ("노드 처리 합계", f"{elapsed:,.0f} ms"),
                ("재작성", retried["forecast"]),
                ("재검색", retried["search"]),
                ("캐시 적중", total["cache_hits"]),
                ("LLM 요청", total["calls"]),
            ]
        )
        if st.session_state.get("reused"):
            st.info("이전 실행 기록을 불러왔습니다. 이번에는 추가 요청이 없습니다.")
        if res.get("inject_error"):
            st.caption(
                "오류 주입 시연 · 첫 전망에 근거 없는 수치를 추가했습니다. 검증 이력에서 C1과 C3을 확인하세요."
            )
        st.html(timeline(trace, finished=True))
        st.caption(
            f"{cost(total)} · 확인된 토큰 {total['tokens']:,}개"
            + (" · 일부 누락" if total["incomplete"] else "")
            + " · 처리 시간은 노드 내부 측정값이며 표시 대기는 제외합니다."
        )
        if res.get("forecast_history"):
            with st.expander("전망 원문과 수정 기록 · JSON"):
                for i, original in enumerate(res["forecast_history"], 1):
                    st.caption(f"{i}차 전망")
                    st.json(original, expanded=False)
        st.button("금융 결과 보기", on_click=navigate, args=("AI 종목 분석",))
    else:
        st.info(
            "아직 금융 실행 기록이 없습니다. 브리핑에서 시장 분석이 가능한 기사를 선택하세요."
        )
        st.button("금융 분석 열기", on_click=navigate, args=("AI 종목 분석",))
    st.markdown("#### 뉴스를 고른 과정")
    html(
        '<div class="steps">'
        + "".join(
            f'<div class="step"><strong>{name}</strong><small>{escape(value)}</small></div>'
            for name, value in edition.steps
        )
        + "</div>"
    )
    st.caption("브리핑 분류는 규칙 기반으로 계산합니다. AI 분석은 사용자가 선택할 때 실행합니다.")
    st.markdown("#### 과거 반응 검증 기록")
    logs = st.session_state.get("reaction_log", {})
    if not logs:
        st.caption("아직 과거 반응을 조회하지 않았습니다.")
    for trace in list(logs.values())[-6:]:
        st.text(f"{trace['ticker']} · {trace['criterion'] or '조건 판정'}")
        if trace["status"] in ("ok", "empty"):
            st.caption("reactions · 동일 조건 검색 → 수정종가와 구간 대조 → 기간별 유효 표본 집계")
            st.text(f"{trace['counts']} · 관측 마감 {trace['cutoff']}")
        if trace["reason"]:
            st.caption("보류 · " + trace["reason"])
