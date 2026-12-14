"""MARKET LENS AI — Streamlit 대시보드.

실행: streamlit run app.py
"""
from __future__ import annotations

import time
from datetime import date

import pandas as pd
import streamlit as st

import config
from src import db
from src import scenarios as SC
from src.agents import graph as G
from src.agents.checks import CHECK_NAMES
from src.analysis.datastore import get_store
from src.llm.client import provider_and_model
from src.report import charts
from src.report.render import limitations, render as render_report
from src.ui import components as C
from src.ui.style import css

st.set_page_config(page_title="MARKET LENS AI", layout="wide", initial_sidebar_state="expanded")


@st.cache_resource(show_spinner="데이터 불러오는 중…")
def load_store():
    return get_store()


def md(html: str) -> None:
    st.markdown(html, unsafe_allow_html=True)


# ====================================================================== 사이드바
with st.sidebar:
    st.markdown("### MARKET LENS AI")
    st.caption("글로벌 뉴스와 과거 시장 데이터를 연결하는 AI 금융 애널리스트")

    store = None
    try:
        store = load_store()
    except Exception as e:
        st.error(f"데이터가 없습니다: {e}")
        st.code("python scripts/build_all.py", language="bash")

    mode_label = st.radio("실행 모드", ["데모(캐시 재생)", "라이브(LLM 호출)"], horizontal=False,
                          help="데모: 미리 만든 LLM 응답 캐시만 사용(네트워크 0회). 라이브: 캐시에 없으면 API 호출.")
    mode = "demo" if mode_label.startswith("데모") else "live"

    scs = SC.load()
    labels = [s["label"] for s in scs] + ["직접 입력 / 최근 뉴스에서 선택"]
    pick = st.selectbox("시나리오", labels, index=0)
    custom = pick == labels[-1]
    sc = None if custom else scs[labels.index(pick)]

    news_items, ticker, t0_hint = [], config.TICKERS[0], None
    if custom:
        ticker = st.selectbox("종목", config.TICKERS)
        src_mode = st.radio("뉴스 입력", ["직접 붙여넣기", "저장된 최근 뉴스"], horizontal=True)
        if src_mode == "직접 붙여넣기":
            title = st.text_input("기사 제목")
            summary = st.text_area("요약(선택)", height=90)
            url = st.text_input("URL(선택)")
            d = st.date_input("발표일", value=date.today())
            if title:
                news_items = [{"title": title, "summary": summary, "url": url, "source": url.split("/")[2] if url.count("/") > 2 else "",
                               "published_at": d.strftime("%Y-%m-%d")}]
                t0_hint = d.strftime("%Y-%m-%d")
        else:
            from src.data.news import load_recent_news, refresh_recent_news
            if mode == "live" and st.button("최근 뉴스 가져오기(GDELT·Alpha Vantage)"):
                with st.spinner("뉴스 수집 중…"):
                    try:
                        n = refresh_recent_news(ticker)
                        st.success(f"새 기사 {n}건 저장")
                    except Exception as e:
                        st.error(f"수집 실패: {e}")
            nd = load_recent_news(ticker)
            if len(nd):
                opts = {f"{r['published_at_utc'][:10]} · {r['title'][:70]} ({r['source']})": r for _, r in nd.iterrows()}
                chosen = st.multiselect("기사 선택(같은 사건 1~3개)", list(opts.keys()), max_selections=3)
                for k in chosen:
                    r = opts[k]
                    news_items.append({"title": r["title"], "summary": r["summary"] or "", "url": r["url"],
                                       "source": r["source"], "published_at": r["published_at_utc"]})
            else:
                st.caption("저장된 뉴스가 없습니다. 라이브 모드에서 '최근 뉴스 가져오기'를 누르세요.")
        inject_default = False
    else:
        ticker = sc["ticker"]
        inject_default = bool(sc.get("inject_error"))

    inject = st.checkbox("검증 시연: 전망에 잘못된 수치 주입", value=inject_default,
                         help="전망 에이전트 1차 출력에 원시 숫자 문장을 끼워 넣어 검증 에이전트가 잡는지 보여줍니다.")
    pacing = st.checkbox("발표용: 단계별로 천천히 표시", value=False, help="노드 사이에 0.6초씩 멈춥니다(계산 결과는 같음).")
    palette = "kr" if st.checkbox("한국식 색상(상승 빨강·하락 파랑)", value=False) else "us"
    run_clicked = st.button("분석 실행", type="primary", disabled=store is None, width="stretch")

    st.divider()
    prov, model = provider_and_model()
    st.caption(f"LLM: {prov} · {model or '(모델 미설정)'}")
    if store is not None:
        counts = db.get_meta("event_counts", {})
        st.caption(f"가격 데이터: ~{store.cal.last().date()} · 사건 {sum(counts.values()) if counts else len(store.events)}건 "
                   f"{counts}")
        st.caption(f"DB 구축: {db.get_meta('built_at', '-')}")

md(css(palette))

# ====================================================================== 상단 배너
if config.IS_SYNTHETIC:
    md('<div class="banner red">⚠ 합성 데이터 모드(DATA_MODE=synthetic) — 화면의 주가 반응은 실제 시장 데이터가 아닌 난수입니다. 개발·화면 확인용.</div>')
if provider_and_model()[0] == "mock":
    md('<div class="banner amber">⚠ MOCK LLM(LLM_PROVIDER=mock) — 문장은 개발용 가짜 응답입니다. 실제 시연 전 Gemini/OpenAI로 바꾸세요.</div>')

# ====================================================================== 실행
if run_clicked and store is not None:
    try:
        inputs = {"news": news_items, "ticker": ticker, "t0_hint": t0_hint, "scenario": "custom"} if custom \
            else SC.to_inputs(sc, store)
    except Exception as e:
        st.error(f"시나리오 준비 실패: {e}")
        inputs = None
    if inputs and not inputs["news"]:
        st.warning("분석할 기사를 입력하거나 선택하세요.")
        inputs = None
    if inputs:
        state = G.initial_state(inputs["news"], inputs["ticker"], mode=mode, scenario=inputs.get("scenario", ""),
                                t0_hint=inputs.get("t0_hint"), inject_error=inject)
        st.session_state["result"] = None
        cols = st.columns([2.2, 1])
        with cols[1]:
            md('<div class="ml-h">에이전트 진행 로그</div>')
            tl_ph = st.empty()
        with cols[0]:
            prog = st.progress(0.0, text="분석 시작")
        acc, steps = dict(state), 0
        order = ["news_agent", "history_agent", "forecast_agent", "critic_agent", "report_agent"]
        for node, _, acc in G.stream(state):
            steps += 1
            tl_ph.markdown(C.timeline(acc.get("trace", [])), unsafe_allow_html=True)
            prog.progress(min((order.index(node) + 1) / len(order), 1.0) if node in order else 1.0,
                          text=f"{node} 완료")
            if pacing:
                time.sleep(0.6)
        G.save_run(acc)
        st.session_state["result"] = acc
        st.session_state["palette"] = palette
        st.rerun()

res = st.session_state.get("result")

# ====================================================================== 헤더
if store is not None:
    tk = (res or {}).get("query_event", {}).get("ticker") or ticker
    px = store.wide[tk].dropna()
    if len(px) > 1:
        md(C.ticker_header(tk, float(px.iloc[-1]), float(px.iloc[-1] / px.iloc[-2] - 1), px.index[-1].strftime("%Y-%m-%d")))

tab_a, tab_e, tab_b, tab_s = st.tabs(["분석", "과거 사건 탐색", "백테스트", "시스템 구조"])

# ====================================================================== 탭1 분석
with tab_a:
    if not res:
        md('<div class="ml-card"><div class="ml-h">시작하기</div>'
           '<div class="ml-li">왼쪽에서 시나리오를 고르고 <b>분석 실행</b>을 누르세요. '
           '5개 에이전트(뉴스 → 과거 사건 → 전망 → 검증 → 보고서)가 순서대로 실행되고, '
           '검증에 걸리면 스스로 재작성·재검색합니다.</div>'
           '<div class="ml-li">• 모든 수치는 코드가 계산하고, LLM은 숫자를 <b>[F3]</b> 같은 Fact ID로만 인용합니다.</div>'
           '<div class="ml-li">• 질의 시점 이후 사건은 유사 사례로 쓰지 않습니다(미래 정보 차단).</div></div>')
    elif res.get("status") == "error":
        st.error(res.get("error", "알 수 없는 오류"))
        if "CacheMiss" in res.get("error", "") or "데모 캐시" in res.get("error", ""):
            st.info("데모 캐시가 없습니다. 라이브 모드로 한 번 실행하거나 `python scripts/build_demo_cache.py`를 실행하세요.")
        md(C.timeline(res.get("trace", [])))
    elif res.get("status") == "out_of_scope":
        st.warning("현재 분석 범위(실적 발표·FOMC·반도체 수출 규제) 밖의 뉴스입니다.")
        md(C.timeline(res.get("trace", [])))
    else:
        pal = st.session_state.get("palette", palette)
        facts, sources = res["facts"], res.get("sources") or {}
        fc, stt, q = res["forecast"], res["stats"], res["query_event"]
        na = res.get("news_analysis") or {}
        cc = (res.get("critique") or {}).get("counter_case") or {}
        rep = res.get("report") or {}
        main, side = st.columns([2.2, 1], gap="medium")
        with main:
            md('<div class="nav">' + "".join(f'<a href="#{a}">{t}</a>' for a, t in
                [("r-sum", "요약"), ("r-base", "기저율"), ("r-sim", "유사 사건"), ("r-fac", "요인"),
                 ("r-sc", "시나리오"), ("r-dev", "반대 근거"), ("r-lim", "한계"), ("r-facts", "계산 근거")]) + "</div>")
            md(f'<div id="r-sum" class="ml-card"><div class="ml-sub">{C.query_line(q)}</div>'
               f'<div style="font-size:18px;font-weight:700;margin:6px 0">{C.render_refs(rep.get("headline", ""), facts, sources)}</div>'
               f'<div class="ml-li">{C.render_refs(rep.get("summary", ""), facts, sources)}</div></div>')
            md(C.kpi_cards(fc, stt))
            md(C.issues_box(res.get("unresolved") or []))

            md('<div id="r-base" class="ml-h">기저율 — 과거 유사 사건의 SPY 대비 누적 초과수익률</div>')
            md(C.base_rate_table(stt, pal))
            mk = next((f for f in facts.values() if f["key"] == "mkt5"), None)
            if q["event_type"] == "fomc" and mk:
                md(f'<div class="ml-sub" style="margin-top:6px">참고: {C.esc(mk["label"])} {C.esc(mk["display"])} '
                   f'— FOMC는 시장 전체 사건이라 초과수익률에 베타 효과가 섞입니다.</div>')
            c1, c2 = st.columns([1, 1.8])
            with c1:
                st.plotly_chart(charts.mean_bars(stt, palette=pal), config={"displayModeBar": False})
            with c2:
                st.plotly_chart(charts.car_path(res.get("similar") or [], res.get("actual_outcome"), palette=pal),
                                config={"displayModeBar": False})

            md(f'<div id="r-sim" class="ml-h">과거 유사 사건 · {C.esc(C.level_note(stt))}</div>')
            md(C.similar_table(res.get("similar") or [], pal))

            md('<div id="r-fac"></div>')
            f1, f2 = st.columns(2)
            with f1:
                md(f'<div class="ml-card"><div class="ml-h">상승 요인</div>{C.factor_list(fc.get("bull_factors"), facts, sources)}</div>')
            with f2:
                md(f'<div class="ml-card"><div class="ml-h">하락 요인</div>{C.factor_list(fc.get("bear_factors"), facts, sources)}</div>')
            md(f'<div class="ml-li"><b>기저율:</b> {C.render_refs(fc.get("base_rate_text", ""), facts, sources)}</div>'
               f'<div class="ml-li"><b>방향 판단 근거:</b> {C.render_refs((fc.get("lean_reason") or {}).get("text", ""), facts, sources)}</div>')

            md('<div id="r-sc" class="ml-h" style="margin-top:14px">조건부 시나리오</div>')
            md(C.scenario_cards(fc.get("scenarios"), facts, sources, len(sources)))

            md('<div id="r-dev" class="ml-h" style="margin-top:14px">반대 근거 — 악마의 변호인</div>')
            d1, d2 = st.columns(2)
            with d1:
                md(f'<div class="ml-card"><div class="ml-h">반대 논거</div>{C.factor_list(cc.get("arguments"), facts, sources)}</div>')
            with d2:
                md(f'<div class="ml-card"><div class="ml-h">과거와 지금의 환경 차이</div>{C.factor_list(cc.get("regime_differences"), facts, sources)}</div>')
            cex = res.get("counterexamples") or []
            if cex:
                md('<div class="ml-sub">반례: ' + C.esc(", ".join(f"{c['t0']} {c['label']}" for c in cex)) + "</div>")

            md('<div id="r-lim" class="ml-h" style="margin-top:14px">불확실성과 한계</div>')
            for l in limitations(res):
                md(f'<div class="ml-li">• {C.esc(l)}</div>')
            act = res.get("actual_outcome") or {}
            if act:
                cells = " · ".join(f"CAR{k} <b>{C.fmt_pct(act.get(f'car{k}'))}</b>" for k in config.HORIZONS)
                md(f'<div class="ml-card"><div class="ml-h">사후 확인 — 이번 사건의 실제 반응 (전망 에이전트에게는 보여주지 않은 값)</div>'
                   f'<div class="ml-li">{cells} <span class="ml-sub">가격 데이터 {C.esc(act.get("available_through", ""))}까지</span></div></div>')

            with st.expander("계산 근거 — Fact 표 (보고서의 모든 숫자)", expanded=False):
                md(f'<div id="r-facts"></div>{C.facts_table(facts)}')
            with st.expander("전망 원문(JSON)과 재작성 이력"):
                for i, h in enumerate(res.get("forecast_history") or [], start=1):
                    st.caption(f"{i}차 전망")
                    st.json(h, expanded=False)
            rkey = f"report_html_{res.get('run_id')}_{pal}"
            if rkey not in st.session_state:
                st.session_state[rkey] = render_report(res, palette=pal).encode("utf-8")
            st.download_button("HTML 보고서 다운로드", st.session_state[rkey],
                               file_name=f"market_lens_{q['ticker']}_{q['t0']}.html", mime="text/html")
            md(f'<div class="ml-disc">{C.esc(config.DISCLAIMER)}</div>')

        with side:
            md(f'<div class="ml-card"><div class="ml-h">에이전트 진행 로그</div>{C.timeline(res.get("trace", []))}</div>')
            kp = "".join(f'<div class="ml-li">• {C.esc(k)}</div>' for k in na.get("key_points", []))
            md(f'<div class="ml-card"><div class="ml-h">뉴스 한국어 요약</div><div class="ml-li">{C.esc(na.get("summary_ko", ""))}</div>{kp}</div>')
            md(f'<div class="ml-card"><div class="ml-h">출처 {len(sources)}개</div>{C.sources_panel(sources)}</div>')

# ====================================================================== 탭2 과거 사건 탐색
with tab_e:
    if store is None:
        st.info("데이터를 먼저 구축하세요.")
    else:
        pal = st.session_state.get("palette", palette)
        e1, e2, e3 = st.columns(3)
        etype = e1.selectbox("사건 유형", ["export_control", "fomc", "earnings"],
                             format_func=lambda x: {"export_control": "반도체 수출 규제", "fomc": "FOMC", "earnings": "실적 발표"}[x])
        etk = e2.selectbox("종목(수익률 기준)", config.TICKERS, key="exp_tk")
        span = e3.radio("기간", ["1Y", "2Y", "5Y", "MAX"], index=3, horizontal=True)
        ev = store.events[store.events["event_type"] == etype]
        er = store.returns[store.returns["ticker"] == etk].merge(ev[["event_id", "title", "attrs", "session", "time_known",
                                                                    "source_url", "event_type"]], on="event_id")
        if span != "MAX":
            cutoff = (store.cal.last() - pd.DateOffset(years=int(span[0]))).strftime("%Y-%m-%d")
            er = er[er["t0"] >= cutoff]
        from src.agents.common import badge_value
        recs = [{"t0": r["t0"], "title": r["title"], "badge": badge_value(r["event_type"], r["attrs"]),
                 "score": 1.0, "car1": r["car1"], "car5": r["car5"], "car20": r["car20"],
                 "overlap5": r["overlap5"], "time_known": r["time_known"], "source_url": r["source_url"],
                 "ret_ticker": ""} for _, r in er.sort_values("t0", ascending=False).iterrows()]
        st.caption(f"{len(recs)}건 · 수출 규제는 1차 출처로 확인된 사건만(INCLUDE_UNVERIFIED_EXPORT={config.INCLUDE_UNVERIFIED_EXPORT})")
        if recs:
            import plotly.graph_objects as go
            dfp = pd.DataFrame(recs).sort_values("t0")
            colors = [f"rgb({'240,68,82' if pal == 'kr' else '16,185,129'})" if (v or 0) > 0 else
                      f"rgb({'49,130,246' if pal == 'kr' else '239,68,68'})" for v in dfp["car5"]]
            fig = go.Figure(go.Bar(x=pd.to_datetime(dfp["t0"]), y=dfp["car5"], marker_color=colors, text=dfp["title"],
                                   width=1000 * 3600 * 24 * 12, textposition="none",
                                   hovertemplate="%{x}<br>%{text}<br>CAR5 %{y:+.2%}<extra></extra>"))
            st.plotly_chart(charts._layout(fig, f"{etk} — 사건별 CAR5", height=280), config={"displayModeBar": False})
        md(C.similar_table(recs, pal))

# ====================================================================== 탭3 백테스트
with tab_b:
    md('<div class="ml-card"><div class="ml-h">백테스트 설계</div>'
       '<div class="ml-li">• 각 사건마다 <b>그 이전 사건만</b>으로 유사 사건을 찾고, 평균 CAR5 부호를 예측(표본 5건 미만·|평균|<0.5%p면 예측 안 함).</div>'
       '<div class="ml-li">• 기준 모델: 항상 상승 / 직전 20일 모멘텀 / 무작위 50%.</div>'
       '<div class="ml-li">• <b>LLM은 백테스트하지 않습니다.</b> LLM은 과거 주가 반응을 이미 학습했을 수 있어 정보 누수가 생깁니다.</div></div>')
    if config.BACKTEST_CSV.exists():
        bt = pd.read_csv(config.BACKTEST_CSV)
        st.plotly_chart(charts.backtest_bars(bt), config={"displayModeBar": False})
        show = bt.copy()
        for c in show.columns:
            if c not in ("구분", "사건 수", "예측 수"):
                show[c] = show[c].map(lambda v: "N/A" if pd.isna(v) else (f"{v:+.2%}" if "CAR" in c else f"{v:.1%}"))
        st.dataframe(show, hide_index=True)
        st.caption("결과가 50% 근처여도 그대로 공개합니다. 목적은 방향 맞히기보다 근거와 불확실성을 수치로 보여주는 것입니다.")
    else:
        st.info("백테스트 결과가 없습니다. `python scripts/run_backtest.py`를 실행하세요.")

# ====================================================================== 탭4 시스템 구조
with tab_s:
    st.graphviz_chart(G.DOT)
    roles = pd.DataFrame([
        ["① 뉴스 수집·분석", "LLM", "사건 유형·종목·속성 분류, 한국어 요약. 사건 DB와 맞으면 T0·속성은 DB 값 사용"],
        ["② 과거 사건 분석", "코드", "유사 사건 검색(L0→L3 자동 확장), CAR1·5·20 집계, 신뢰도 라벨, Fact 등록"],
        ["③ 전망 분석", "LLM", "기저율 + 조건부 시나리오. 숫자는 [F#]로만 인용"],
        ["④ 검증(악마의 변호인)", "코드+LLM", "C1~C9 결정론적 체크 + 반대 논거. 재작성(최대 2회)·재검색 판단"],
        ["⑤ 보고서 생성", "코드+LLM", "11개 섹션 보고서, Fact·출처 칩, HTML 다운로드"],
    ], columns=["에이전트", "주체", "역할"])
    st.dataframe(roles, hide_index=True)
    st.dataframe(pd.DataFrame([[k, v] for k, v in CHECK_NAMES.items()], columns=["체크", "내용"]), hide_index=True)
    with st.expander("LangGraph mermaid"):
        st.code(G.mermaid() or "(mermaid 생성 실패)", language="text")
