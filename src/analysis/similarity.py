"""유사 사건 검색 (PLAN §8 + 피드백 반영).

핵심 규칙
- 질의 시점 이후 사건은 절대 쓰지 않는다: candidate.t0 < query.t0 (미래 정보 차단)
- 주 속성(surprise_class / action / direction)은 L0~L2에서 하드 필터.
  → 완화(ease) 사건이 강화(tighten) 사건의 유사 사례로 섞이지 않는다. L3에서만 푼다.

확장 단계
- L0: 같은 유형 + 같은 종목(수출 규제는 affected_tickers 포함) + 주 속성 일치 + 점수 >= 임계값
- L1: 점수 임계값 해제(보조 속성 완화)
- L2: 종목 범위 확장 — 시장 사건은 affected 조건 해제(해당 종목 수익률로), 종목 사건은 동종 종목 포함
- L3: 주 속성 조건 해제(방향 무관, 경고 표시)
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

import config
from src.analysis.textsim import similarity

PRIMARY = {"earnings": "surprise_class", "fomc": "action", "export_control": "direction"}

LEVEL_DESC = {
    0: "같은 종목·같은 방향·유사도 기준 충족",
    1: "유사도 기준 완화(보조 속성 무시)",
    2: "종목 범위 확장(동종/전체 사건의 해당 종목 반응)",
    3: "방향 조건 해제(반대 방향 사건 포함, 참고용)",
}


@dataclass
class Query:
    event_type: str
    ticker: str
    attrs: dict
    t0: str
    description: str
    event_id: str | None = None


def _named(attrs: dict, ticker: str) -> bool:
    return ticker in (attrs.get("named_tickers") or [])


def attr_score(q: Query, c_attrs: dict, c_ticker_for_named: str) -> float:
    et = q.event_type
    qa = q.attrs or {}
    s = 0.0
    if et == "earnings":
        if qa.get("surprise_class") == c_attrs.get("surprise_class"):
            s += 0.6
        a, b = qa.get("surprise_pct"), c_attrs.get("surprise_pct")
        if a is not None and b is not None:
            s += 0.4 * max(0.0, 1 - abs(float(a) - float(b)) / 20.0)
    elif et == "fomc":
        if qa.get("action") == c_attrs.get("action"):
            s += 0.6
        if qa.get("size_bp") == c_attrs.get("size_bp"):
            s += 0.2
        if qa.get("cycle_position") == c_attrs.get("cycle_position"):
            s += 0.2
    elif et == "export_control":
        if qa.get("direction") == c_attrs.get("direction"):
            s += 0.6
        if qa.get("scope") == c_attrs.get("scope"):
            s += 0.2
        if _named(qa, q.ticker) == _named(c_attrs, c_ticker_for_named):
            s += 0.2
    return round(s, 4)


def candidates(store, q: Query, level: int) -> pd.DataFrame:
    """level에 맞는 후보 (event, return_ticker) 행과 점수를 돌려준다."""
    ev = store.events
    ev = ev[(ev["event_type"] == q.event_type) & (ev["t0"] < q.t0)]
    if q.event_id:
        ev = ev[ev["event_id"] != q.event_id]
    prim = PRIMARY[q.event_type]
    q_prim = (q.attrs or {}).get(prim)
    rows = []
    for _, e in ev.iterrows():
        a = e["attrs"]
        if level < 3 and q_prim not in (None, "unknown") and a.get(prim) != q_prim:
            continue  # 주 속성 하드 필터 (L0~L2)
        if e["scope"] == "market":
            if level < 2 and q.event_type == "export_control" and q.ticker not in (a.get("affected_tickers") or []):
                continue
            ret_tickers = [q.ticker]
        else:
            ret_tickers = [q.ticker] + (config.PEERS.get(q.ticker, []) if level >= 2 else [])
            if e["ticker"] not in ret_tickers:
                continue
            ret_tickers = [e["ticker"]]
        for rt in ret_tickers:
            sa = attr_score(q, a, rt)
            st = similarity(q.description, e["description"] or e["title"])
            score = config.SIM_ATTR_WEIGHT * sa + config.SIM_TEXT_WEIGHT * st
            rows.append({"event_id": e["event_id"], "ret_ticker": rt, "attr_score": sa,
                         "text_score": round(st, 4), "score": round(score, 4)})
    df = pd.DataFrame(rows, columns=["event_id", "ret_ticker", "attr_score", "text_score", "score"])
    if df.empty:
        return df
    if level == 0:
        df = df[df["score"] >= config.SIM_THRESHOLD]
    ret = store.returns.rename(columns={"ticker": "ret_ticker"})
    df = df.merge(ret, on=["event_id", "ret_ticker"], how="inner")
    meta = store.events[["event_id", "title", "attrs", "session", "time_known", "source_url", "event_type"]]
    df = df.merge(meta, on="event_id", how="left")
    df = mask_unknown_at_query(store, df, q.t0)
    df = df.sort_values(["score", "t0"], ascending=[False, False]).head(config.SIM_TOP_K)
    return df.sort_values("t0").reset_index(drop=True)


def mask_unknown_at_query(store, df: pd.DataFrame, q_t0: str) -> pd.DataFrame:
    """질의 T0 시점에 아직 끝나지 않은 수익률 구간은 지운다(백테스트·전망 모두 미래 정보 차단).

    예: 질의 T0 3거래일 전 사건의 CAR5는 T0 이후 가격이 필요하므로 NaN 처리.
    """
    if df.empty:
        return df
    import json

    df = df.copy()
    qpos = store.cal.position(q_t0)
    if qpos < 0:
        qpos = int(store.cal.index.searchsorted(pd.Timestamp(q_t0)))
    cpos = df["t0"].map(store.cal.position)
    for k in config.HORIZONS:
        m = (cpos + k - 1) >= qpos
        for col in (f"car{k}", f"raw{k}", f"mkt{k}"):
            df.loc[m, col] = np.nan
    if "path_json" in df.columns:
        def cut(row_path, p):
            arr = json.loads(row_path) if isinstance(row_path, str) else []
            limit = qpos - p - 1  # 이 j까지(포함)는 질의 시점에 알 수 있음
            return json.dumps([v if (j - config.PATH_PRE) <= limit else None for j, v in enumerate(arr)])
        df["path_json"] = [cut(a, p) for a, p in zip(df["path_json"], cpos)]
    return df


def search_with_expansion(store, q: Query, start_level: int = 0,
                          min_n: int = config.MIN_SAMPLE) -> tuple[pd.DataFrame, int, list[dict]]:
    """표본이 min_n 이상이 될 때까지 단계를 올린다. (결과, 최종 단계, 단계별 로그)"""
    log = []
    level = start_level
    df = pd.DataFrame()
    while level <= config.MAX_EXPANSION_LEVEL:
        df = candidates(store, q, level)
        n = int(df[f"car{config.MAIN_HORIZON}"].notna().sum()) if len(df) else 0
        log.append({"level": level, "n": n, "desc": LEVEL_DESC[level]})
        if n >= min_n:
            break
        level += 1
    return df, min(level, config.MAX_EXPANSION_LEVEL), log


def future_leak(df: pd.DataFrame, q_t0: str) -> list[str]:
    if df is None or df.empty:
        return []
    return df.loc[df["t0"] >= q_t0, "event_id"].tolist()


def opposite_sign(df: pd.DataFrame, mean_val: float, horizon: int = config.MAIN_HORIZON) -> pd.DataFrame:
    if df is None or df.empty or mean_val is None or np.isnan(mean_val) or mean_val == 0:
        return df.iloc[0:0] if df is not None else pd.DataFrame()
    col = f"car{horizon}"
    return df[np.sign(df[col]) == -np.sign(mean_val)]
