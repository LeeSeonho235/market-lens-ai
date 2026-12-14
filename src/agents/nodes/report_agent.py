"""5) 보고서 생성 에이전트. 구조화된 보고서 데이터를 만들고 전망을 저장한다.

화면·HTML 렌더링은 src/report/ 에서 이 데이터를 읽어 그린다.
"""
from __future__ import annotations

import json
import math
import sqlite3
from datetime import datetime

import config
from src import db
from src.agents.checks import ID_IN_TEXT, find_raw_numbers
from src.agents.common import TYPE_KO, attrs_ko, dumps, load_prompt
from src.agents.facts import FactRegistry
from src.agents.schemas import ReportSummary
from src.agents.state import trace_event
from src.analysis.datastore import get_store
from src.llm.usage import tool
from src.llm.client import CacheMiss, LLMError, complete_json, schema_hint

NODE = "report_agent"


def _summary_from_facts(state: dict) -> dict:
    fr = FactRegistry(state["facts"])
    fc = state["forecast"]
    title = {
        "상승": "과거에는 시장보다 좋은 성과를 보였습니다.",
        "하락": "과거에는 시장보다 부진했습니다.",
        "중립": "과거 사례만으로는 방향을 정하기 어렵습니다.",
    }[fc["lean"]]
    return {
        "headline": title,
        "summary": f"유사 사건 [{fr.id_of('n')}]건에서 시장 대비 5거래일 성과는 평균 [{fr.id_of('mean5')}]입니다. "
                   f"시장을 앞선 비율은 [{fr.id_of('hit5')}]입니다.",
    }


def _save_forecast(state: dict, run_id: str) -> bool:
    """저장하는 기준 가격도 CAR 계산과 같은 사건 직전 거래일에 맞춘다."""
    store, q, fc = get_store(), state["query_event"], state["forecast"]
    base = store.cal.before(q["t0"])
    if base is None:
        return False
    try:
        base_close = float(store.wide.at[base, q["ticker"]])
        base_spy = float(store.wide.at[base, config.MARKET])
        if not (math.isfinite(base_close) and math.isfinite(base_spy)):
            return False
        db.execute("INSERT OR REPLACE INTO forecasts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                   (run_id, datetime.now().isoformat(timespec="seconds"), q["ticker"], q["event_type"],
                    q["t0"], fc["lean"], fc["confidence"], config.MAIN_HORIZON, base.strftime("%Y-%m-%d"),
                    base_close, base_spy, json.dumps(fc, ensure_ascii=False)))
    except (KeyError, ValueError, TypeError, sqlite3.Error, OSError):
        return False
    return True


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
                            mode=state.get("mode", "live"), mock_fn=lambda: _summary_from_facts(state))
        summ, llm_meta = res.data, {"cached": res.cached, "tokens": res.tokens, "model": res.model}
        # 전망 검증이 끝난 뒤에 작성되는 요약에도 같은 숫자·인용 규칙을 적용한다.
        texts = (summ["headline"], summ["summary"])
        known = set(state["facts"]) | set(state.get("sources") or {})
        if any(find_raw_numbers(t) for t in texts):
            summ, note = _summary_from_facts(state), " (출처 없는 수치가 있어 계산 결과로 요약)"
        elif any(ref not in known for t in texts for ref in ID_IN_TEXT.findall(t)):
            summ, note = _summary_from_facts(state), " (확인할 수 없는 인용이 있어 계산 결과로 요약)"
    except Exception as e:
        reason = str(e) if isinstance(e, (CacheMiss, LLMError)) else type(e).__name__
        summ, llm_meta, note = _summary_from_facts(state), {"error": reason}, f" (템플릿 요약 사용 · {reason})"
    report = {"headline": summ["headline"], "summary": summ["summary"],
              "generated_for": q["t0"], "disclaimer": config.DISCLAIMER}
    tool("검증된 전망 저장 요청")
    report["saved"] = _save_forecast(state, state.get("run_id", ""))
    if not report["saved"]:
        note += " · 전망 기록 저장 실패"
    return {"report": report, "status": "ok",
            "trace": [trace_event(NODE, "done", "보고서 생성 완료" + note, llm=llm_meta)]}
