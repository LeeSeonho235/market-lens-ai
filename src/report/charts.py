"""plotly 차트."""
from __future__ import annotations

import numpy as np
import plotly.graph_objects as go

import config
from src.ui.style import PALETTES


def _layout(fig: go.Figure, title: str, light: bool = False, height: int = 320) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, font=dict(size=14)), height=height, margin=dict(l=40, r=16, t=44, b=70),
        template="plotly_white" if light else "plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=-0.30, font=dict(size=11)), font=dict(size=12),
    )
    fig.update_yaxes(tickformat="+.0%", zeroline=True, zerolinewidth=1, gridcolor="rgba(150,150,150,.15)")
    fig.update_xaxes(gridcolor="rgba(150,150,150,.10)")
    return fig


def car_path(similar: list[dict], actual: dict | None = None, light: bool = False, palette: str = "us") -> go.Figure:
    xs = list(range(-config.PATH_PRE, config.PATH_POST + 1))
    fig = go.Figure()
    mat = []
    for r in similar:
        p = r.get("path") or []
        if len(p) != len(xs):
            continue
        y = [np.nan if v is None else v for v in p]
        mat.append(y)
        fig.add_trace(go.Scatter(x=xs, y=y, mode="lines", line=dict(width=1, color="rgba(160,160,170,.35)"),
                                 name=r["t0"], hovertemplate=f"{r['t0']}<br>T%{{x}}: %{{y:+.2%}}<extra></extra>",
                                 showlegend=False))
    if mat:
        m = np.array(mat, dtype=float)
        mean = np.nanmean(m, axis=0)
        n = np.sum(~np.isnan(m), axis=0)
        se = np.nanstd(m, axis=0, ddof=1) / np.sqrt(np.maximum(n, 1))
        hi, lo = mean + 1.645 * se, mean - 1.645 * se
        fig.add_trace(go.Scatter(x=xs + xs[::-1], y=list(hi) + list(lo[::-1]), fill="toself",
                                 fillcolor="rgba(45,212,191,.15)", line=dict(width=0), name="평균 ±90% 구간",
                                 hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=xs, y=mean, mode="lines", line=dict(width=3, color="#2dd4bf"),
                                 name=f"유사 사건 평균 (n={len(mat)})",
                                 hovertemplate="T%{x}: %{y:+.2%}<extra>평균</extra>"))
    if actual and actual.get("path"):
        y = [np.nan if v is None else v for v in actual["path"]]
        fig.add_trace(go.Scatter(x=xs, y=y, mode="lines+markers", line=dict(width=2, color="#f59e0b", dash="dot"),
                                 marker=dict(size=4), name="이번 사건 실제(사후 확인)",
                                 hovertemplate="T%{x}: %{y:+.2%}<extra>이번 사건</extra>"))
    fig.add_vline(x=0, line=dict(color="rgba(200,200,200,.5)", dash="dash"))
    fig.add_annotation(x=0, y=1, yref="paper", text="T0", showarrow=False, yanchor="bottom")
    fig.update_xaxes(title_text="T0 기준 거래일", dtick=5)
    return _layout(fig, "SPY 대비 누적 초과수익률 · T0-1 기준", light)


def mean_bars(stats: dict, light: bool = False, palette: str = "us") -> go.Figure:
    p = PALETTES[palette]
    hs = config.HORIZONS
    means = [stats["aggs"][str(h)]["mean"] for h in hs]
    meds = [stats["aggs"][str(h)]["median"] for h in hs]
    cols = [f"rgb({p['up']})" if (m or 0) > 0 else f"rgb({p['down']})" for m in means]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=[f"CAR{h}" for h in hs], y=means, marker_color=cols, name="평균", hovertemplate="%{x} 평균 %{y:+.2%}<extra></extra>"))
    fig.add_trace(go.Scatter(x=[f"CAR{h}" for h in hs], y=meds, mode="markers", name="중앙값",
                             marker=dict(symbol="diamond", size=10, color="#e5e7eb" if not light else "#111827")))
    labels = ["—" if m is None else f"{m:+.2%}" for m in means]
    fig.update_xaxes(tickmode="array", tickvals=[f"CAR{h}" for h in hs],
                     ticktext=[f"CAR{h}<br>{label}" for h, label in zip(hs, labels)])
    return _layout(fig, "기간별 평균과 중앙값", light)


def backtest_bars(summary, light: bool = False) -> go.Figure:
    row = summary[summary["구분"] == "전체"].iloc[0] if len(summary) else None
    fig = go.Figure()
    if row is not None:
        names = ["MARKET LENS 적중률", "기준: 항상 상승", "기준: 모멘텀", "기준: 무작위"]
        vals = [row[n] for n in names]
        lo, hi = row["95% CI 하한"], row["95% CI 상한"]
        err = dict(type="data", symmetric=False, array=[hi - vals[0], 0, 0, 0],
                   arrayminus=[vals[0] - lo, 0, 0, 0], color="#fbbf24", thickness=2, width=10) \
            if (lo == lo and hi == hi) else None
        fig.add_trace(go.Bar(x=["정량 모델", "항상 상승", "모멘텀", "무작위"], y=vals, error_y=err,
                             marker_color=["#2dd4bf", "#6b7280", "#6b7280", "#4b5563"],
                             text=[("N/A" if v != v else f"{v:.1%}") for v in vals], textposition="inside",
                             insidetextanchor="middle", textfont=dict(size=13)))
        fig.add_hline(y=0.5, layer="below", line=dict(color="rgba(200,200,200,.5)", dash="dot"))
    fig = _layout(fig, "방향 적중률 · 노란 선은 95% 신뢰구간", light)
    fig.update_yaxes(tickformat=".0%", range=[0, 1])
    return fig
