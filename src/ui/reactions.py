"""전체 적격 사건을 기간별로 집계한다. 유사도 순위 기반 분석과 독립적인 화면이다."""
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.analysis.reactions import reaction_for
from src.briefing.feeds import safe_url
from src.ui.dashboard import html, metrics


def _pct(value, unit="%"):
    return "—" if value is None else f"{value:+.2f}{unit}"


def _timeline(report, uid):
    horizon = st.segmented_control("비교 기간", (1, 5, 20), default=5, required=True,
                                   format_func=lambda k: f"{k}거래일", key="duration_" + uid)
    sample = [r for r in report["rows"] if not r[f"reason{horizon}"]]
    if not sample:
        st.info("비교 가능한 과거 사례 없음")
        return
    dates = [r["announced_date"] for r in sample]
    fig = go.Figure()
    for field, name, color in (("raw", report["ticker"], "#51dec3"), ("mkt", "SPY", "#91a4fd")):
        fig.add_bar(x=dates, y=[r[f"{field}{horizon}"] for r in sample],
                    name=name, marker_color=color, hovertemplate="%{x} · %{y:+.2f}%<extra>%{fullData.name}</extra>")
    fig.update_layout(template="plotly_dark", height=345, margin=dict(l=48, r=12, b=80, t=42), barmode="group",
                      font=dict(color="#ccdbea"), legend=dict(orientation="h", y=1.21, font=dict(color="#ccdbea")), yaxis_ticksuffix="%",
                      xaxis=dict(type="category", tickangle=-38), hovermode="x",
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    fig.update_xaxes(tickfont=dict(color="#ccdbea"), automargin=True, showticklabels=True)
    fig.update_yaxes(tickfont=dict(color="#ccdbea"), automargin=True, showticklabels=True, gridcolor="#253442", zerolinecolor="#728298")
    st.plotly_chart(fig, key="chart_" + uid, config={"displayModeBar": False}, theme=None)
    chosen = st.selectbox("발표일별 검산", dates, index=len(dates)-1, key="day_" + uid)
    row = next(r for r in sample if r["announced_date"] == chosen)
    html(f"""<div class="board detail-price">
        <div class="line"><b>{escape(row['title'])}</b><small>T0 · {row['t0']}</small></div>
        <div class="desc">수정종가　{row['base_date']}　${row['base_price']:,.2f}
        → {row[f'end{horizon}']}　${row[f'close{horizon}']:,.2f}</div>
        <div class="line"><strong class="green">{report['ticker']} {_pct(row[f'raw{horizon}'])}</strong>
        <span>SPY {_pct(row[f'mkt{horizon}'])}　·　CAR {_pct(row[f'car{horizon}'], '%p')}</span></div></div>""")
    if safe_url(row["source_url"]):
        st.link_button("발표 근거 확인", row["source_url"])
    st.caption("누적수익률은 직전 거래일 수정종가 대비 T0 포함 종료일의 변화율입니다. CAR는 종목과 SPY의 일별 수익률 차이를 더한 값입니다.")


def _detail_table(report):
    rows = []
    for r in report["rows"]:
        line = {"발표일": r["announced_date"],
                **{f"{k}일": _pct(r[f"raw{k}"]) for k in (1, 5, 20)},
                "종목": r["ticker"], "방향": r["direction"],
                "사건": r["title"], "기준일": r["base_date"], "T0": r["t0"], "원출처": r["source_url"]}
        for k in (1, 5, 20):
            line.update({f"{k}일 종료": r[f"end{k}"],
                         f"SPY {k}일": _pct(r[f"mkt{k}"]), f"CAR {k}일": _pct(r[f"car{k}"], "%p"),
                         f"제외 {k}일": r[f"reason{k}"] or "—"})
        rows.append(line)
    if rows:
        st.caption(f"{report['ticker']} 누적수익률 · 오른쪽으로 밀면 SPY, CAR, 원문과 제외 사유가 보입니다.")
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                     column_config={"원출처": st.column_config.LinkColumn(display_text="원문"),
                                    "발표일": st.column_config.TextColumn(width=94, pinned=True),
                                    **{f"{k}일": st.column_config.TextColumn(width=68) for k in (1,5,20)}})
    if report["excluded"]:
        st.caption(f"수익률 계산 전 비교 조건으로 제외한 사건 {len(report['excluded'])}건")
        st.dataframe(pd.DataFrame(report["excluded"]).rename(columns={
            "announced_date":"발표일", "title":"사건", "ticker":"종목", "reason":"제외 사유",
            "direction":"방향", "event_id":"사건 ID"}), hide_index=True, width="stretch")


def show(card):
    options = list(card["links"])
    if not options:
        st.info("관련성이 확인된 관심 종목이 없어 과거 반응 비교를 보류합니다.")
        return
    ticker = st.selectbox("과거 반응 비교 종목", options, key="history_ticker_" + card["key"])
    report = reaction_for(card, ticker)
    uid = card["key"] + "_" + ticker
    history = st.session_state.setdefault("reaction_log", {})
    counts = " · ".join(f"{k}일 {r['n']}건" for k, r in report["horizons"].items())
    history[uid] = dict(ticker=ticker, status=report["status"], reason=report["reason"],
                        counts=counts, criterion=report["criterion"], cutoff=report["cutoff"])
    st.markdown("#### 동일 조건의 과거 주가 반응")
    if report["criterion"]:
        st.text(f"{ticker} · {report['criterion']} · 적격 사건 전체")
    if report["status"] in ("unknown", "error"):
        st.info(report["reason"])
        return
    st.caption(f"사건 기준 {report['comparison_date']} ET　·　관측 마감 {report['cutoff']}　·　신규 T0 {report['t0'] or '미확정'}")
    st.caption("AI 종목 분석의 유사도 상위 사례와 집계 방식이 다릅니다. 동일 종목·유형·방향에서 먼저 표본을 고릅니다.")
    if report["status"] == "empty":
        st.info(report["reason"])
    else:
        metrics([(f"{k}일 · {h['n']}건", h["label"] or _pct(h["median"])) for k, h in report["horizons"].items()])
        st.caption("수치는 거래일별 누적수익률 중앙값입니다. 5건 미만은 개별 사례만 표시합니다.")
        for k, h in report["horizons"].items():
            if h["up"] is not None:
                st.caption(f"{k}일　상승 {h['up']}/{h['n']}건 · 보합 {h['flat']}건 · SPY 중앙값 {_pct(h['mkt'])} · CAR 중앙값 {_pct(h['car'], '%p')}")
        _timeline(report, uid)
    for note in report["notes"]:
        st.caption(note)
    st.caption("과거 관측치이며 이번 결과를 보장하지 않습니다. 시장 여건과 동시 사건에 따라 결과가 달라지며 인과관계를 뜻하지 않습니다.")
    with st.expander("사건별 수익률 표와 제외 근거", expanded=True):
        for k, h in report["horizons"].items():
            if h["excluded"]:
                st.caption(f"{k}거래일 제외 · " + " / ".join(f"{s} {n}건" for s,n in h["excluded"].items()))
        _detail_table(report)
