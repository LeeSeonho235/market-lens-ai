"""2) 과거 사건 분석 에이전트 (코드 중심).

- 유사 사건을 찾고, 표본이 부족하면 스스로 검색 범위를 넓힌다(단계별 로그를 남김).
- 1·5·20거래일 CAR 집계, 신뢰도 라벨, 기저율 방향, 반례, 시장 환경을 Fact로 등록한다.
- 질의 사건의 실제 반응(사후 확인)은 따로 계산해 두지만 전망 에이전트에게는 넘기지 않는다.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

import config
from src.agents.common import badge_value, numberless_label
from src.agents.facts import FactRegistry, fmt_num, fmt_pct
from src.llm.usage import tool
from src.agents.state import trace_event
from src.analysis import context as ctxmod
from src.analysis.datastore import get_store
from src.analysis.event_study import (LABEL_REF, aggregate, base_lean, confidence_label,
                                      daily_returns, window_stats)
from src.analysis.similarity import LEVEL_DESC, Query, future_leak, opposite_sign, search_with_expansion

NODE = "history_agent"


def _f(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else float(x)


def _similar_records(df: pd.DataFrame) -> list[dict]:
    out = []
    for _, r in df.iterrows():
        out.append({
            "event_id": r["event_id"], "t0": r["t0"], "title": r["title"], "event_type": r["event_type"],
            "ret_ticker": r["ret_ticker"], "score": _f(r["score"]), "attr_score": _f(r["attr_score"]),
            "text_score": _f(r["text_score"]),
            **{f"car{k}": _f(r[f"car{k}"]) for k in config.HORIZONS},
            **{f"raw{k}": _f(r[f"raw{k}"]) for k in config.HORIZONS},
            **{f"mkt{k}": _f(r[f"mkt{k}"]) for k in config.HORIZONS},
            "pre5": _f(r["pre5"]), "overlap5": int(r["overlap5"]), "session": r["session"],
            "time_known": int(r["time_known"]), "source_url": r["source_url"],
            "badge": badge_value(r["event_type"], r["attrs"]),
            "label": numberless_label(r["event_type"], r["attrs"], r["title"]),
            "path": json.loads(r["path_json"]) if isinstance(r["path_json"], str) else [],
        })
    return out


def run(state: dict) -> dict:
    tool("SQLite · 사건과 SPY 수정종가")
    store = get_store()
    qd = state["query_event"]
    q = Query(event_type=qd["event_type"], ticker=qd["ticker"], attrs=qd["attrs"], t0=qd["t0"],
              description=qd["description"], event_id=qd.get("event_id"))
    start = int(state.get("expansion_level") or 0)
    tool("과거 표본 검색")
    df, level, exp_log = search_with_expansion(store, q, start_level=start)
    H = config.MAIN_HORIZON

    tool("CAR 집계 · 부트스트랩")
    aggs = {k: aggregate(df[f"car{k}"].values if len(df) else []) for k in config.HORIZONS}
    a5 = aggs[H]
    code_label = confidence_label(a5)
    if level >= 3:
        code_label = LABEL_REF  # 방향 조건을 푼 표본은 방향 판단에 쓰지 않는다
    lean = base_lean(a5) if level < 3 else "중립"
    leak = future_leak(df, q.t0)
    overlap_share = float(df["overlap5"].mean()) if len(df) else 0.0
    unknown_share = float((df["time_known"] == 0).mean()) if len(df) else 0.0

    # ---------------- Facts (등록 순서 고정)
    fr = FactRegistry()
    ids = list(df["event_id"]) if len(df) else []
    fr.add("n", f"유사 사건 표본 수(CAR{H} 기준)", a5["n"], str(a5["n"]), "건",
           f"검색 단계 L{level}: {LEVEL_DESC[level]}", ids)
    for k in config.HORIZONS:
        a = aggs[k]
        fr.add(f"mean{k}", f"평균 CAR{k} (SPY 대비 누적 초과수익률)", _f(a["mean"]), fmt_pct(a["mean"]), "%",
               f"mean(sum AR[T0..T0+{k - 1}])", ids)
        fr.add(f"median{k}", f"중앙값 CAR{k}", _f(a["median"]), fmt_pct(a["median"]), "%", "median", ids)
        fr.add(f"hit{k}", f"상승 비율 CAR{k} (>0)", _f(a["hit"]), fmt_pct(a["hit"], signed=False, digits=1),
               "%", f"{a['up']}개 상승 / {a['down']}개 하락", ids)
        fr.add(f"ci_lo{k}", f"평균 CAR{k} 90% 신뢰구간 하한", _f(a["ci_lo"]), fmt_pct(a["ci_lo"]), "%",
               f"부트스트랩 {config.BOOTSTRAP_N}회, seed={config.BOOTSTRAP_SEED}", ids)
        fr.add(f"ci_hi{k}", f"평균 CAR{k} 90% 신뢰구간 상한", _f(a["ci_hi"]), fmt_pct(a["ci_hi"]), "%",
               f"부트스트랩 {config.BOOTSTRAP_N}회, seed={config.BOOTSTRAP_SEED}", ids)
    if len(df) and df[f"car{H}"].notna().any():
        worst = df.loc[df[f"car{H}"].idxmin()]
        best = df.loc[df[f"car{H}"].idxmax()]
        fr.add("worst", f"최악 사례 CAR{H} ({worst['t0']})", _f(worst[f"car{H}"]), fmt_pct(worst[f"car{H}"]),
               "%", worst["event_id"], [worst["event_id"]])
        fr.add("best", f"최고 사례 CAR{H} ({best['t0']})", _f(best[f"car{H}"]), fmt_pct(best[f"car{H}"]),
               "%", best["event_id"], [best["event_id"]])
    fr.add("overlap", f"다른 사건과 겹친 비율(T0-2~T0+{H - 1})", overlap_share,
           fmt_pct(overlap_share, signed=False, digits=0), "%", "overlap5 평균", ids)
    fr.add("pre5", "사전 반영 평균(T0-5~T0-1 누적 초과수익률)",
           _f(df["pre5"].mean()) if len(df) else None,
           fmt_pct(df["pre5"].mean()) if len(df) else "N/A", "%", "mean(sum AR[T0-5..T0-1])", ids)
    fr.add("time_unknown", "발표 시각 미상 사건 비율", unknown_share, fmt_pct(unknown_share, signed=False, digits=0),
           "%", "time_known=0 비율 (높으면 CAR1 신뢰도 낮음)", ids)
    if q.event_type == "fomc" and len(df):
        m5 = df[f"mkt{H}"].mean()
        fr.add("mkt5", f"SPY 원수익률 평균 {H}거래일(시장 전체 반응)", _f(m5), fmt_pct(m5), "%",
               "FOMC는 시장 전체 사건이라 초과수익률에 베타 효과가 섞임", ids)

    # 시장 환경 (질의 T0 직전 기준)
    pf = ctxmod.price_features(store.wide, q.ticker, q.t0)
    fr.add("mom20", f"{q.ticker} 직전 20거래일 수익률", _f(pf["mom20"]), fmt_pct(pf["mom20"]), "%", "P[t-1]/P[t-21]-1")
    fr.add("vol60", f"{q.ticker} 60일 실현 변동성(연율)", _f(pf["vol60"]), fmt_pct(pf["vol60"], signed=False, digits=1),
           "%", "std(r)*sqrt(252)")
    fr.add("dist52w", f"{q.ticker} 52주 고점 대비", _f(pf["dist52w"]), fmt_pct(pf["dist52w"]), "%", "P/max(P,252)-1")
    tvn = ctxmod.then_vs_now(store.context, [s for s in (df["t0"].tolist() if len(df) else [])], q.t0)
    for sid, name, unit_fmt in (("VIXCLS", "VIX", lambda v: fmt_num(v, 1)),
                                ("DFF", "실효 연방기금금리", lambda v: fmt_num(v, 2, "%"))):
        then, now = tvn.get(sid, (np.nan, np.nan))
        fr.add(f"{sid}_now", f"현재 {name}(T0 직전)", _f(now), unit_fmt(now), "", f"FRED {sid}")
        fr.add(f"{sid}_then", f"유사 사건 당시 평균 {name}", _f(then), unit_fmt(then), "", f"FRED {sid}", ids)

    # 반례(평균과 반대 부호)
    opp = opposite_sign(df, a5["mean"]) if len(df) else df
    counterexamples = [{"event_id": r["event_id"], "t0": r["t0"],
                        "label": numberless_label(r["event_type"], r["attrs"], r["title"]),
                        "car5_fact": None} for _, r in opp.head(5).iterrows()] if len(df) else []

    # 사후 확인: 질의 사건의 실제 반응(전망 에이전트에는 전달하지 않음)
    actual = {}
    pos = store.cal.position(q.t0)
    if pos > 0:
        st = window_stats(store.wide, daily_returns(store.wide), q.ticker, q.t0, store.cal)
        if st:
            actual = {k: _f(v) for k, v in st.items() if k.startswith(("car", "raw", "mkt", "pre"))}
            actual["path"] = json.loads(st["path_json"])
            actual["available_through"] = store.cal.last().strftime("%Y-%m-%d")

    stats = {
        "aggs": {str(k): {kk: _f(vv) if isinstance(vv, float) else vv for kk, vv in aggs[k].items()}
                 for k in config.HORIZONS},
        "code_label": code_label, "base_lean": lean, "level": level, "future_leak": leak,
        "overlap_share": overlap_share, "time_unknown_share": unknown_share,
        "overlap_fact": fr.id_of("overlap"),
    }
    steps = " → ".join(f"L{e['level']}: {e['n']}건" for e in exp_log)
    msg = (f"유사 사건 검색 {steps}. 최종 L{level}({LEVEL_DESC[level]}), 표본 {a5['n']}건, "
           f"평균 CAR{H} {fmt_pct(a5['mean'])}, 코드 신뢰도 '{code_label}'")
    badges = ["검색 확장"] if level > start else []
    if level >= 3:
        badges.append("방향 무관 포함")
    if state.get("scenario", "").startswith("briefing/") and (level >= 3 or a5["n"] < config.MIN_SAMPLE or leak):
        return {"status": "withheld", "stats": stats, "similar": _similar_records(df),
                "trace": [trace_event(NODE, "stop", msg + " · 동일 방향의 검증 가능한 표본 부족으로 전망 보류")]}
    return {
        "similar": _similar_records(df), "expansion_level": level, "expansion_log": exp_log,
        "stats": stats, "facts": fr.to_dict(), "counterexamples": counterexamples,
        "actual_outcome": actual,
        "trace": [trace_event(NODE, "done", msg, badges=badges, expansion=exp_log)],
    }
