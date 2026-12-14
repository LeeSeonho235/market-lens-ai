"""정량 코어 백테스트 (PLAN §11).

- 각 사건 E(종목별)에 대해 E.t0 이전 사건만으로 유사 사건 검색(L0~L2, 에이전트와 같은 규칙)
- n >= MIN_SAMPLE 이고 |평균 CAR5| >= 0.5%p 이면 그 부호를 예측, 아니면 '중립(미예측)'
- 정답: E의 실제 CAR5 부호
- 기준 모델: 항상 상승 / 모멘텀 sign(CAR[-20,-1]) / 무작위 50%
- LLM은 백테스트하지 않는다(과거 주가 반응을 이미 학습했을 수 있어 정보 누수).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

import config
from src.analysis.similarity import Query, candidates

H = config.MAIN_HORIZON


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (c - h, c + h)


def _momentum(store, ticker: str, t0: str) -> float:
    rets = store.wide.pct_change(fill_method=None)
    pos = store.cal.position(t0)
    if pos < 21:
        return np.nan
    idx = store.cal.index
    ar = (rets[ticker] - rets[config.MARKET]).reindex(idx)
    seg = ar.iloc[pos - 20:pos]
    return float(seg.sum()) if seg.notna().all() else np.nan


def run(store, max_level: int = 2) -> pd.DataFrame:
    ev = store.events.set_index("event_id")
    rows = []
    for _, r in store.returns.iterrows():
        actual = r[f"car{H}"]
        if pd.isna(actual):
            continue
        e = ev.loc[r["event_id"]]
        q = Query(event_type=e["event_type"], ticker=r["ticker"], attrs=e["attrs"], t0=r["t0"],
                  description=e["description"], event_id=r["event_id"])
        sims, level = pd.DataFrame(), 0
        for level in range(0, max_level + 1):
            sims = candidates(store, q, level)
            if len(sims) and sims[f"car{H}"].notna().sum() >= config.MIN_SAMPLE:
                break
        vals = sims[f"car{H}"].dropna() if len(sims) else pd.Series(dtype=float)
        n = len(vals)
        mean = float(vals.mean()) if n else np.nan
        if n >= config.MIN_SAMPLE and abs(mean) >= config.LEAN_THRESHOLD:
            pred = 1 if mean > 0 else -1
        else:
            pred = 0
        mom = _momentum(store, r["ticker"], r["t0"])
        rows.append({
            "event_id": r["event_id"], "event_type": e["event_type"], "ticker": r["ticker"],
            "t0": r["t0"], "n_similar": n, "level": level, "mean_similar": mean,
            "pred": pred, "actual": float(actual), "actual_sign": 1 if actual > 0 else -1,
            "momentum": mom,
        })
    return pd.DataFrame(rows)


def summarize(pred: pd.DataFrame) -> pd.DataFrame:
    out = []
    groups = [("전체", pred)] + [(t, g) for t, g in pred.groupby("event_type")]
    for name, g in groups:
        total = len(g)
        made = g[g["pred"] != 0]
        # 모멘텀 비교가 불가능한 행은 세 모델의 적중률에서 동일하게 제외한다.
        predicted = len(made)
        made = made[made["momentum"].notna() & (made["momentum"] != 0)]
        k = int((made["pred"] == made["actual_sign"]).sum())
        lo, hi = wilson(k, len(made))
        up_k = int((made["actual_sign"] == 1).sum())
        mom_k = int((np.sign(made["momentum"]) == made["actual_sign"]).sum())
        follow = (made["pred"] * made["actual"]).mean() if len(made) else np.nan
        out.append({
            "구분": name, "사건 수": total,
            "예측 수": predicted, "비교 수": len(made), "커버리지": predicted / total if total else np.nan,
            "MARKET LENS 적중률": k / len(made) if len(made) else np.nan,
            "95% CI 하한": lo, "95% CI 상한": hi,
            "신호 따를 때 평균 CAR5": follow,
            "기준: 항상 상승": up_k / len(made) if len(made) else np.nan,
            "기준: 모멘텀": mom_k / len(made) if len(made) else np.nan,
            "기준: 무작위": 0.5,
        })
    return pd.DataFrame(out)
