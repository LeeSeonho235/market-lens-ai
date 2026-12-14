"""시장 환경 지표(코드 계산 → Fact). 악마의 변호인이 '과거와 지금의 차이'를 말할 때 쓴다."""
from __future__ import annotations

import numpy as np
import pandas as pd

import config


def _asof(series: pd.Series, d) -> float:
    s = series.dropna()
    s = s[s.index < pd.Timestamp(d)]
    return float(s.iloc[-1]) if len(s) else np.nan


def price_features(wide: pd.DataFrame, ticker: str, t0) -> dict:
    px = wide[ticker].dropna()
    px = px[px.index < pd.Timestamp(t0)]
    mk = wide[config.MARKET].dropna()
    mk = mk[mk.index < pd.Timestamp(t0)]
    out = {"mom20": np.nan, "vol60": np.nan, "dist52w": np.nan, "rel20": np.nan}
    if len(px) > 60:
        r = px.pct_change().dropna()
        out["mom20"] = float(px.iloc[-1] / px.iloc[-21] - 1)
        out["vol60"] = float(r.iloc[-60:].std() * np.sqrt(252))
        out["dist52w"] = float(px.iloc[-1] / px.iloc[-252:].max() - 1)
        if len(mk) > 21:
            out["rel20"] = out["mom20"] - float(mk.iloc[-1] / mk.iloc[-21] - 1)
    return out


def macro_features(ctx: pd.DataFrame, t0) -> dict:
    out = {}
    for sid in ("DFF", "DGS10", "VIXCLS"):
        out[sid] = _asof(ctx[sid], t0) if (ctx is not None and sid in ctx.columns) else np.nan
    return out


def then_vs_now(ctx: pd.DataFrame, t0_list: list[str], t0_now: str) -> dict:
    """유사 사건 당시 평균 vs 현재."""
    out = {}
    for sid in ("DFF", "VIXCLS"):
        if ctx is None or sid not in ctx.columns:
            out[sid] = (np.nan, np.nan)
            continue
        then = [_asof(ctx[sid], d) for d in t0_list]
        then = [x for x in then if not np.isnan(x)]
        out[sid] = (float(np.mean(then)) if then else np.nan, _asof(ctx[sid], t0_now))
    return out
