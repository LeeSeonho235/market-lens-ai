"""4) 검증 에이전트 — 악마의 변호인.

(a) 결정론적 체크 C1~C9  (b) LLM 반론(반대 논거·환경 차이·중대 문제 여부)
판정: expand_search(재검색) / revise_forecast(재작성) / pass
"""
from __future__ import annotations

import config
from src.agents.checks import CHECK_NAMES, check_forecast, check_sample, sanitize_numbers
from src.agents.common import dumps, load_prompt
from src.agents.facts import FactRegistry
from src.agents.schemas import CounterCase
from src.agents.state import trace_event
from src.llm.usage import tool
from src.llm.client import complete_json, schema_hint

NODE = "critic_agent"


def _mock(state: dict) -> dict:
    fr = FactRegistry(state["facts"])
    i = fr.id_of
    args = [{"text": f"추정한 평균의 신뢰구간은 [{i('ci_lo5')}]부터 [{i('ci_hi5')}]까지입니다.",
             "refs": [i("ci_lo5"), i("ci_hi5")]},
            {"text": f"일부 사례가 평균을 크게 바꿀 수 있어 가운데 값인 [{i('median5')}]도 함께 보세요.",
             "refs": [i("median5")]}]
    if i("worst"):
        args.append({"text": f"시장을 기준으로 성과가 가장 낮았던 경우는 [{i('worst')}]입니다.", "refs": [i("worst")]})
    reg = [{"text": f"발표 직전의 시장 변동성 지수(VIX) [{i('VIXCLS_now')}]와 과거 사례 평균 [{i('VIXCLS_then')}]을 비교하세요.",
            "refs": [i("VIXCLS_now"), i("VIXCLS_then")]},
           {"text": f"발표 직전 금리 [{i('DFF_now')}]와 당시 평균 [{i('DFF_then')}]의 차이로 반응이 달라질 수 있습니다.",
            "refs": [i("DFF_now"), i("DFF_then")]}]
    return {"arguments": args, "regime_differences": reg, "material": False, "material_reason": ""}


def _counter_case(state: dict) -> tuple[dict, dict]:
    fr = FactRegistry(state["facts"])
    prompt = "\n".join([
        "[검토할 전망]", dumps(state["forecast"]),
        "[Fact 표]", fr.table_text(),
        f"[코드 신뢰도 라벨] {state['stats']['code_label']} / [기저율 방향] {state['stats']['base_lean']}",
        f"[출력 JSON 스키마]\n{schema_hint(CounterCase)}",
    ])
    res = complete_json("critic", load_prompt("critic"), prompt, CounterCase, mode=state.get("mode", "live"),
                        mock_fn=lambda: _mock(state))
    cc = dict(res.data)
    removed = 0
    for k in ("arguments", "regime_differences"):
        items = []
        for it in cc.get(k, []):
            t, n = sanitize_numbers(it.get("text", ""))
            removed += n
            items.append({**it, "text": t})
        cc[k] = items
    cc["sanitized_numbers"] = removed
    return cc, {"cached": res.cached, "tokens": res.tokens, "model": res.model}


def run(state: dict) -> dict:
    st = state["stats"]
    fc = state["forecast"]
    retries = dict(state.get("retries") or {"forecast": 0, "search": 0})
    level = int(state.get("expansion_level") or 0)
    n = int(st["aggs"][str(config.MAIN_HORIZON)]["n"])
    ctx = {
        "fact_ids": list(state["facts"].keys()),
        "source_ids": list((state.get("sources") or {}).keys()),
        "code_label": st["code_label"], "base_lean": st["base_lean"],
        "overlap_share": st.get("overlap_share", 0), "overlap_fact": st.get("overlap_fact"),
        "counterexample_ids": [c["event_id"] for c in state.get("counterexamples") or []],
    }
    tool("C1~C9 · 근거와 표본 검사")
    sample_issues = check_sample(n, st.get("future_leak", []))
    fc_issues = check_forecast(fc, ctx)
    cc, llm_meta = _counter_case(state)
    if cc.get("material"):
        fc_issues.append({"code": "LLM", "detail": f"반론 에이전트가 중대한 문제 지적: {cc.get('material_reason', '')}"})

    can_expand = retries.get("search", 0) < config.MAX_SEARCH_RETRIES and level < config.MAX_EXPANSION_LEVEL
    can_revise = retries.get("forecast", 0) < config.MAX_FORECAST_RETRIES
    codes = [i["code"] for i in sample_issues + fc_issues]
    update: dict = {}
    if any(c in ("C8", "C9") for c in codes) and can_expand:
        verdict = "expand_search"
        retries["search"] = retries.get("search", 0) + 1
        update["expansion_level"] = level + 1
    elif fc_issues and can_revise:
        verdict = "revise_forecast"
        retries["forecast"] = retries.get("forecast", 0) + 1
    elif codes:
        verdict = "withheld"
        update["status"] = "withheld"
    else:
        verdict = "pass"
    issues = sample_issues + fc_issues
    unresolved = issues if verdict == "withheld" else []

    names = ", ".join(f"{i['code']}({CHECK_NAMES.get(i['code'], '')})" for i in issues) or "위반 없음"
    verdict_ko = {"expand_search": "검색 범위 확장 요청", "revise_forecast": "전망 재작성 요청",
                  "pass": "통과", "withheld": "한도 도달 → 전망과 보고서 저장 보류"}[verdict]
    badges = [i["code"] for i in issues]
    msg = f"체크 결과: {names} → {verdict_ko}"
    update.update({
        "critique": {"verdict": verdict, "issues": issues, "counter_case": cc},
        "retries": retries, "unresolved": unresolved,
        "trace": [trace_event(NODE, "stop" if unresolved else "done" if verdict == "pass" else "retry", msg, badges=badges,
                              verdict=verdict, issues=issues, llm=llm_meta)],
    })
    return update


def route(state: dict) -> str:
    v = (state.get("critique") or {}).get("verdict", "pass")
    return {"expand_search": "history_agent", "revise_forecast": "forecast_agent"}.get(v, "report_agent")
