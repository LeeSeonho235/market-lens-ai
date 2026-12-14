"""5) 보고서 생성 에이전트. 구조화된 보고서 데이터를 만들고 전망을 저장한다.

화면·HTML 렌더링은 src/report/ 에서 이 데이터를 읽어 그린다.
"""
from __future__ import annotations

import json
from datetime import datetime

import config
from src import db
from src.agents.checks import find_raw_numbers
from src.agents.common import TYPE_KO, attrs_ko, dumps, load_prompt
from src.agents.facts import FactRegistry
from src.agents.schemas import ReportSummary
from src.agents.state import trace_event
from src.analysis.datastore import get_store
from src.llm.usage import tool
from src.llm.client import CacheMiss, LLMError, complete_json, schema_hint

NODE = "report_agent"


def _mock(state: dict) -> dict:
    fr = FactRegistry(state["facts"])
    fc = state["forecast"]
    return {"headline": f"과거 유사 사건 기준 5거래일 경향은 '{fc['lean']}'이며 신뢰도는 '{fc['confidence']}'입니다.",
            "summary": f"유사 사건 [{fr.id_of('n')}]건의 평균 CAR5는 [{fr.id_of('mean5')}]입니다. "
                       f"(MOCK 요약 — 실제 LLM 연결 시 문장이 바뀝니다.)"}


def _fallback(state: dict) -> dict:
    fr = FactRegistry(state["facts"])
    fc = state["forecast"]
    return {"headline": f"과거 유사 사건 기준 5거래일 경향: {fc['lean']} (신뢰도 {fc['confidence']})",
            "summary": f"유사 사건 [{fr.id_of('n')}]건, 평균 CAR5 [{fr.id_of('mean5')}], "
                       f"상승 비율 [{fr.id_of('hit5')}]."}


def _save_forecast(state: dict, run_id: str) -> None:
    try:
        store = get_store()
        q = state["query_event"]
        last = store.cal.last()
        base_close = float(store.wide[q["ticker"]].dropna().iloc[-1])
        base_spy = float(store.wide[config.MARKET].dropna().iloc[-1])
        fc = state["forecast"]
        db.execute("INSERT OR REPLACE INTO forecasts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                   (run_id, datetime.now().isoformat(timespec="seconds"), q["ticker"], q["event_type"],
                    q["t0"], fc["lean"], fc["confidence"], config.MAIN_HORIZON, last.strftime("%Y-%m-%d"),
                    base_close, base_spy, json.dumps(fc, ensure_ascii=False)))
    except Exception:
        pass


def run(state: dict) -> dict:
    if state.get("unresolved") or (state.get("critique") or {}).get("verdict") != "pass":
        return {"status": "withheld", "trace": [trace_event(NODE, "stop", "검증 미통과로 전망 저장 보류")]}
    q = state["query_event"]
    fc = state["forecast"]
    fr = FactRegistry(state["facts"])
    prompt = "\n".join([
        f"[사건] {TYPE_KO[q['event_type']]} / {q['ticker']} / T0 {q['t0']} / {attrs_ko(q['event_type'], q['attrs'])}",
        "[검증된 전망]", dumps(fc),
        "[Fact 표]", fr.table_text(),
        f"[출력 JSON 스키마]\n{schema_hint(ReportSummary)}",
    ])
    note = ""
    try:
        res = complete_json("report", load_prompt("report"), prompt, ReportSummary,
                            mode=state.get("mode", "live"), mock_fn=lambda: _mock(state))
        summ, llm_meta = res.data, {"cached": res.cached, "tokens": res.tokens, "model": res.model}
        if find_raw_numbers(summ["headline"]) or find_raw_numbers(summ["summary"]):
            summ, note = _fallback(state), " (요약 문장에 원시 숫자 → 템플릿 요약으로 대체)"
    except Exception as e:
        reason = str(e) if isinstance(e, (CacheMiss, LLMError)) else type(e).__name__
        summ, llm_meta, note = _fallback(state), {"error": reason}, f" (템플릿 요약 사용 · {reason})"
    report = {"headline": summ["headline"], "summary": summ["summary"],
              "generated_for": q["t0"], "disclaimer": config.DISCLAIMER}
    tool("검증된 전망 저장 요청")
    _save_forecast(state, state.get("run_id", ""))
    return {"report": report, "status": "ok",
            "trace": [trace_event(NODE, "done", "보고서 생성 완료" + note, llm=llm_meta)]}
