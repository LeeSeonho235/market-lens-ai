"""이벤트 스터디 계산 (PLAN §7). 모든 수치는 여기서 코드로 계산한다.

r_t      = P_t / P_{t-1} - 1                (수정종가)
AR_t     = r_{i,t} - r_{SPY,t}              (시장조정 초과수익률)
CAR(k)   = sum_{j=0}^{k-1} AR_{T0+j}        k in {1, 5, 20}
RAW(k)   = P_{T0+k-1} / P_{T0-1} - 1
MKT(k)   = SPY의 RAW(k)                      (FOMC처럼 시장 전체 사건에서 같이 보여줌)
PRE      = sum_{j=-5}^{-1} AR_{T0+j}
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

import config
from src.data.calendar import TradingCalendar

LABEL_REF = "참고용(표본 부족)"
LABEL_LOW = "낮음"
LABEL_MID = "보통"
LABEL_RANK = {LABEL_REF: 0, LABEL_LOW: 1, LABEL_MID: 2}


def daily_returns(wide: pd.DataFrame) -> pd.DataFrame:
    return wide.pct_change(fill_method=None)


def window_stats(wide: pd.DataFrame, rets: pd.DataFrame, ticker: str, t0, cal: TradingCalendar,
                 market: str = config.MARKET) -> dict | None:
    pos = cal.position(t0)
    if pos < 1 or ticker not in wide.columns or market not in wide.columns:
        return None
    idx = cal.index
    ar = (rets[ticker] - rets[market]).reindex(idx)
    px = wide[ticker].reindex(idx)
    mk = wide[market].reindex(idx)
    base_px, base_mk = px.iloc[pos - 1], mk.iloc[pos - 1]
    out: dict = {"ticker": ticker, "t0": pd.Timestamp(t0).strftime("%Y-%m-%d")}
    for k in config.HORIZONS:
        end = pos + k - 1
        if end >= len(idx) or pd.isna(base_px):
            out[f"car{k}"] = np.nan
            out[f"raw{k}"] = np.nan
            out[f"mkt{k}"] = np.nan
            continue
        seg = ar.iloc[pos:end + 1]
        out[f"car{k}"] = float(seg.sum()) if seg.notna().all() else np.nan
        out[f"raw{k}"] = float(px.iloc[end] / base_px - 1)
        out[f"mkt{k}"] = float(mk.iloc[end] / base_mk - 1)
    pre = ar.iloc[max(pos - 5, 0):pos]
    out["pre5"] = float(pre.sum()) if len(pre) == 5 and pre.notna().all() else np.nan
    # 차트용 누적 초과수익률 경로. T0-1 종가를 0으로 맞춘다.
    #   j >= 0 : AR(T0..T0+j) 합  (= CAR(j+1))
    #   j <  0 : -AR(T0+j+1..T0-1) 합  (T0-1에서 0, 그 이전은 사전 움직임)
    path = []
    for j in range(-config.PATH_PRE, config.PATH_POST + 1):
        p = pos + j
        if p < 0 or p >= len(idx):
            path.append(None)
            continue
        seg = ar.iloc[pos:p + 1] if j >= 0 else ar.iloc[p + 1:pos]
        if seg.notna().all():
            s = float(seg.sum())
            path.append(round(s if j >= 0 else -s, 6))
        else:
            path.append(None)
    out["path_json"] = json.dumps(path)
    return out


def compute_event_returns(events: pd.DataFrame, wide: pd.DataFrame, cal: TradingCalendar) -> pd.DataFrame:
    """scope=market 사건은 5종목 모두, scope=ticker 사건은 해당 종목만 계산."""
    rets = daily_returns(wide)
    rows = []
    for _, e in events.iterrows():
        tickers = config.TICKERS if e["scope"] == "market" else [e["ticker"]]
        for t in tickers:
            st = window_stats(wide, rets, t, e["t0"], cal)
            if st is None:
                continue
            st["event_id"] = e["event_id"]
            rows.append(st)
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df = mark_overlaps(df, cal)
    cols = ["event_id", "ticker", "t0", "car1", "car5", "car20", "raw1", "raw5", "raw20",
            "mkt1", "mkt5", "mkt20", "pre5", "overlap1", "overlap5", "overlap20", "path_json"]
    return df[cols]


def mark_overlaps(er: pd.DataFrame, cal: TradingCalendar) -> pd.DataFrame:
    """같은 종목의 다른 사건(유형 무관)이 [T0-2, T0+k-1] 안에 있으면 overlap=1.

    FOMC·수출 규제는 5종목 모두에 행이 있으므로 실적 발표와 겹치는 것도 잡힌다(피드백 반영).
    """
    er = er.copy()
    pos = er["t0"].map(lambda d: cal.position(d))
    er["_pos"] = pos
    for k in config.HORIZONS:
        flags = []
        for i, r in er.iterrows():
            same = er[(er["ticker"] == r["ticker"]) & (er["event_id"] != r["event_id"])]
            lo, hi = r["_pos"] - 2, r["_pos"] + k - 1
            flags.append(int(((same["_pos"] >= lo) & (same["_pos"] <= hi)).any()))
        er[f"overlap{k}"] = flags
    return er.drop(columns="_pos")


# ------------------------------------------------------------------ 집계
def bootstrap_ci(x: np.ndarray, n_boot: int = config.BOOTSTRAP_N, level: float = config.CI_LEVEL,
                 seed: int = config.BOOTSTRAP_SEED) -> tuple[float, float]:
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    if len(x) < 2:
        return (np.nan, np.nan)
    rng = np.random.default_rng(seed)
    means = rng.choice(x, size=(n_boot, len(x)), replace=True).mean(axis=1)
    a = (1 - level) / 2
    return float(np.quantile(means, a)), float(np.quantile(means, 1 - a))


def aggregate(values) -> dict:
    x = np.asarray(values, dtype=float)
    x = x[~np.isnan(x)]
    n = int(len(x))
    if n == 0:
        return {"n": 0, "mean": np.nan, "median": np.nan, "std": np.nan, "hit": np.nan,
                "up": 0, "down": 0, "ci_lo": np.nan, "ci_hi": np.nan}
    lo, hi = bootstrap_ci(x)
    return {
        "n": n, "mean": float(x.mean()), "median": float(np.median(x)),
        "std": float(x.std(ddof=1)) if n > 1 else np.nan,
        "hit": float((x > 0).mean()), "up": int((x > 0).sum()), "down": int((x <= 0).sum()),
        "ci_lo": lo, "ci_hi": hi,
    }


def confidence_label(agg: dict) -> str:
    """코드가 정하는 신뢰도. LLM은 이보다 높게 쓸 수 없다(C4). '높음'은 쓰지 않는다."""
    n = agg.get("n", 0)
    if n < config.MIN_SAMPLE:
        return LABEL_REF
    lo, hi, hit = agg.get("ci_lo"), agg.get("ci_hi"), agg.get("hit")
    ci_has_zero = (lo is None or hi is None or np.isnan(lo) or np.isnan(hi) or (lo <= 0 <= hi))
    if n < 15 or ci_has_zero:
        return LABEL_LOW
    if hit >= 0.6 or hit <= 0.4:
        return LABEL_MID
    return LABEL_LOW


def base_lean(agg: dict) -> str:
    m = agg.get("mean")
    if agg.get("n", 0) < config.MIN_SAMPLE or m is None or np.isnan(m) or abs(m) < config.LEAN_THRESHOLD:
        return "중립"
    return "상승" if m > 0 else "하락"
