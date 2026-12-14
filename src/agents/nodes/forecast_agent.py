"""3) 전망 분석 에이전트 (LLM). 숫자는 Fact ID로만 인용한다."""
from __future__ import annotations

import config
from src.agents.common import TYPE_KO, attrs_ko, dumps, load_prompt
from src.agents.facts import FactRegistry
from src.agents.schemas import Forecast
from src.agents.state import trace_event
from src.llm.usage import tool
from src.llm.client import complete_json, schema_hint

NODE = "forecast_agent"
INJECTED_TEXT = "과거 유사 사건 이후 주가는 평균 15.3% 상승했습니다."


def build_prompt(state: dict) -> str:
    q = state["query_event"]
    st = state["stats"]
    fr = FactRegistry(state["facts"])
    na = state.get("news_analysis") or {}
    srcs = state.get("sources") or {}
    lines = [
        f"[사건] {TYPE_KO[q['event_type']]} / 종목 {q['ticker']} / T0 {q['t0']} / {attrs_ko(q['event_type'], q['attrs'])}",
        f"[뉴스 요약] {na.get('summary_ko', '')}",
        "[출처] " + "; ".join(f"{k}: {v['title']}" for k, v in sorted(srcs.items())),
        f"[코드 신뢰도 라벨] {st['code_label']}",
        f"[기저율 방향(평균 CAR{config.MAIN_HORIZON} 기준)] {st['base_lean']}",
        f"[검색 단계] L{st['level']}",
        "[Fact 표 — 숫자는 이 ID로만 인용]",
        fr.table_text(),
    ]
    cex = state.get("counterexamples") or []
    if cex:
        lines.append("[반례 목록 — 평균과 반대로 움직인 사례]")
        lines += [f"{c['event_id']} | {c['t0']} | {c['label']}" for c in cex]
    if st.get("overlap_share", 0) > config.OVERLAP_ALERT:
        lines.append(f"[겹침 비율 경고] {st.get('overlap_fact')} 를 인용해 언급할 것")
    crit = state.get("critique") or {}
    if crit.get("issues") and state.get("forecast"):
        lines.append("[검증 에이전트 지적 사항 — 모두 고칠 것]")
        lines += [f"{i['code']}: {i['detail']}" for i in crit["issues"]]
        lines.append("[이전 전망]")
        lines.append(dumps(state["forecast"]))
    lines.append(f"[출력 JSON 스키마]\n{schema_hint(Forecast)}")
    return "\n".join(lines)


def _mock(state: dict) -> dict:
    fr = FactRegistry(state["facts"])
    st = state["stats"]
    i = fr.id_of
    lean = st["base_lean"]
    cex = state.get("counterexamples") or []
    src = sorted((state.get("sources") or {}).keys())[:1]
    bear_ref = [i("ci_lo5")] + ([i("worst")] if i("worst") else [])
    out = {
        "base_rate_text": (f"과거 유사 사건 [{i('n')}]건의 5거래일 누적 초과수익률은 평균 [{i('mean5')}], "
                           f"중앙값 [{i('median5')}], 시장을 앞선 비율 [{i('hit5')}]입니다."),
        "bull_factors": [{"text": f"과거 비슷한 사건에서 시장보다 성과가 좋았던 비율은 [{i('hit5')}]입니다.",
                          "refs": [i("hit5")]}],
        "bear_factors": [{"text": f"과거 평균의 90% 신뢰구간 하한은 [{i('ci_lo5')}]입니다.",
                          "refs": [x for x in bear_ref if x]}],
        "scenarios": [{"condition": "새 발표가 기존 예상을 바꾼다면",
                       "tendency": f"과거 평균과 달라질 수 있습니다. 직전 변동성도 함께 보세요. [{i('vol60')}]",
                       "horizon": 5, "refs": [i("vol60")] + src}],
        "lean": lean,
        "lean_reason": {"text": "과거 평균과 표본의 크기, 비교한 사건의 범위를 반영했습니다.", "refs": [i("mean5")]},
        "horizon_days": 5,
        "confidence": st["code_label"],
        "counterexamples_mentioned": [cex[0]["event_id"]] if cex else [],
    }
    if cex:
        side = "bull_factors" if st["aggs"]["5"]["mean"] < 0 else "bear_factors"
        out[side].append({"text": f"{cex[0]['t0']} 사례처럼 평균과 반대로 움직인 경우가 있습니다.",
                                    "refs": [i("hit5")]})
    if st.get("overlap_share", 0) > config.OVERLAP_ALERT:
        out["bear_factors"].append({"text": f"다른 사건과 겹친 비율 [{i('overlap')}]이 높아 해석에 주의가 필요합니다.",
                                    "refs": [i("overlap")]})
    return out


def run(state: dict) -> dict:
    retries = dict(state.get("retries") or {"forecast": 0, "search": 0})
    tool("Fact ID · 조건부 전망")
    prompt = build_prompt(state)
    res = complete_json("forecast", load_prompt("forecast"), prompt, Forecast, mode=state.get("mode", "live"),
                        mock_fn=lambda: _mock(state))
    fc = res.data
    badges = []
    if state.get("inject_error") and retries.get("forecast", 0) == 0:
        fc = dict(fc)
        fc["bull_factors"] = list(fc.get("bull_factors", [])) + [{"text": INJECTED_TEXT, "refs": []}]
        badges.append("오류 주입(시연)")
    attempt = retries.get("forecast", 0) + 1
    msg = f"{attempt}차 전망: 방향 '{fc['lean']}', 신뢰도 '{fc['confidence']}', 상승 요인 {len(fc['bull_factors'])}개 / 하락 요인 {len(fc['bear_factors'])}개"
    if attempt > 1:
        badges.append("재작성")
    hist = list(state.get("forecast_history") or []) + [fc]
    return {"forecast": fc, "forecast_history": hist, "retries": retries,
            "trace": [trace_event(NODE, "done", msg, badges=badges,
                                  llm={"cached": res.cached, "tokens": res.tokens, "model": res.model})]}
