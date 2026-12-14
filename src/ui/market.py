"""MARKET LENS AI — Streamlit 대시보드.

실행: streamlit run app.py
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import config
from src import db
from src import scenarios as SC
from src.agents import graph as G
from src.agents.checks import CHECK_NAMES
from src.briefing.feeds import safe_url
from src.llm.client import provider_and_model
from src.report import charts
from src.report.render import limitations
from src.report.render import render as render_report
from src.ui import components as C
from src.ui.dashboard import metrics, navigate


def md(html):
    st.html('<div class="ml-scroll">' + html + "</div>")


def controls(mode, store):
    demo = mode == "demo"
    if demo:
        st.caption("데모에서는 저장해 둔 6개 사례를 볼 수 있습니다. 직접 입력은 라이브 모드에서 가능합니다.")
    else:
        st.caption("공개 기사만 입력해 주세요. 분석할 기사와 종목을 AI에 보내며 이용료가 발생할 수 있습니다.")
    scs = SC.load()
    labels = [s["label"] for s in scs]
    if not demo:
        labels.append("직접 입력 / 최근 뉴스에서 선택")
    pick = st.selectbox("시나리오", labels, index=0)
    custom = not demo and pick == labels[-1]
    sc = None if custom else scs[labels.index(pick)]

    news_items, ticker, t0_hint = [], config.TICKERS[0], None
    if custom:
        ticker = st.selectbox("종목", config.TICKERS)
        src_mode = st.radio(
            "뉴스 입력", ["직접 붙여넣기", "저장된 최근 뉴스"], horizontal=True
        )
        if src_mode == "직접 붙여넣기":
            title = st.text_input("기사 제목", max_chars=350)
            summary = st.text_area("요약(선택)", height=90, max_chars=800)
            url = st.text_input("URL(선택)", max_chars=600)
            today = datetime.now(ZoneInfo("America/New_York")).date()
            d = st.date_input("발표일 · 미국 동부 기준", value=today, max_value=today)
            if url and not safe_url(url):
                st.warning("공개 HTTP(S) 원문 주소를 입력하세요.")
            elif title.strip():
                news_items = [
                    {
                        "title": title,
                        "summary": summary,
                        "url": url,
                        "source": url.split("/")[2] if url.count("/") > 2 else "",
                        "published_at": d.strftime("%Y-%m-%d"),
                    }
                ]
                t0_hint = d.strftime("%Y-%m-%d")
        else:
            from src.data.news import load_recent_news, refresh_recent_news

            if mode == "live" and st.button("최근 뉴스 가져오기(GDELT·Alpha Vantage)"):
                with st.spinner("뉴스 수집 중…"):
                    try:
                        n = refresh_recent_news(ticker)
                        st.success(f"새 기사 {n}건 저장")
                    except Exception:  # noqa: BLE001 - 공급자별 오류 본문을 노출하지 않는다.
                        st.error("수집에 실패했습니다. 기존 뉴스를 유지합니다.")
            nd = load_recent_news(ticker)
            if len(nd):
                opts = {
                    f"{r['published_at_utc'][:10]} · {r['title'][:70]} ({r['source']})": r
                    for _, r in nd.iterrows()
                }
                chosen = st.multiselect(
                    "기사 선택(같은 사건 1~3개)", list(opts.keys()), max_selections=3
                )
                for k in chosen:
                    r = opts[k]
                    news_items.append(
                        {
                            "title": r["title"],
                            "summary": r["summary"] or "",
                            "url": r["url"],
                            "source": r["source"],
                            "published_at": r["published_at_utc"],
                        }
                    )
            else:
                st.caption(
                    "저장된 뉴스가 없습니다. 라이브 모드에서 '최근 뉴스 가져오기'를 누르세요."
                )
        inject_default = False
    else:
        ticker = sc["ticker"]
        inject_default = bool(sc.get("inject_error"))

    # 데모에 없는 조합으로 전환하면 저장된 응답이 없어 실패한다.
    inject = inject_default
    with st.expander("시연 속도와 색상" if demo else "시연과 색상 설정"):
        if not demo:
            inject = st.checkbox(
                "검증 시연용으로 잘못된 수치 넣기",
                value=inject_default, key="inject_" + (sc["id"] if sc else "custom"),
                help="첫 전망에 근거 없는 문장을 넣어 스스로 수정하는 과정을 보여 줍니다.",
            )
        pacing = st.checkbox("처리 단계를 천천히 보여주기", value=False)
        palette = "kr" if st.checkbox("한국식 색상(상승 빨강·하락 파랑)") else "us"
    run_clicked = st.button(
        "분석 실행", type="primary", disabled=store is None, width="stretch"
    )

    if not run_clicked:
        return None, palette
    try:
        inp = (
            {
                "news": news_items,
                "ticker": ticker,
                "t0_hint": t0_hint,
                "scenario": "custom",
            }
            if custom
            else SC.to_inputs(sc, store)
        )
    except (KeyError, ValueError, IndexError):
        st.error("시나리오 데이터와 종목을 확인하세요.")
        return None, palette
    if not inp["news"]:
        st.warning("분석할 기사를 입력하거나 선택하세요.")
        return None, palette
    inp["inject_error"] = inject
    inp["pacing"] = pacing
    return inp, palette


def _download(res, palette):
    q = res["query_event"]
    rkey = f"report_html_{res['run_id']}_{palette}"
    if st.session_state.get("latest_html_key") != rkey:
        st.session_state["latest_html"] = render_report(res, palette=palette).encode("utf-8")
        st.session_state["latest_html_key"] = rkey
    st.download_button(
        "HTML 보고서 다운로드", st.session_state["latest_html"], on_click="ignore",
        file_name=f"market_lens_{q['ticker']}_{q['t0']}.html", mime="text/html",
        type="primary",
    )


def _record():
    st.button("에이전트 기록 보기", on_click=navigate, args=("에이전트 모니터",))


def show(store, mode, palette, res):
    if not res:
        prov, model = provider_and_model()
        if mode == "demo" and store is not None and not db.query_one(
            "SELECT 1 FROM llm_cache WHERE provider=? AND model=?", (prov, model)
        ):
            st.info(
                "이 모델에는 저장된 시연 결과가 없습니다. 키 없이 보려면 run.bat 또는 "
                "run.command로 시작하세요. 터미널에서는 python scripts/offline_demo.py를 실행하세요."
            )
        md('<div class="ml-card"><div class="ml-h">결과를 읽는 법</div>'
           '<div class="ml-li">비슷한 사건이 있었을 때 이 종목이 미국 시장보다 얼마나 잘했는지 비교합니다. '
           '과거 사례 수와 전망이 틀릴 수 있는 이유도 함께 보여드립니다.</div></div>')
        return
    if res.get("status") != "ok" or not res.get("report"):
        trace = res.get("trace", [])
        reason = trace[-1].get("message") if trace else ""
        if res.get("status") == "error":
            error = res.get("error") or "분석에 실패했습니다. 설정과 입력을 확인하세요."
            if "CacheMiss" in error or "데모 캐시" in error:
                st.error("이 분석의 저장 결과가 없습니다. run.bat 또는 run.command로 시연을 시작하세요.")
            else:
                st.error(error.split(" · ", 2)[-1] if error.count(" · ") >= 2 else error)
        elif res.get("status") == "out_of_scope":
            st.warning("실적 발표, 미국 기준금리 결정, 반도체 수출 규제만 분석할 수 있습니다.")
        else:
            st.warning(reason or "근거가 부족해 전망을 저장하지 않았습니다.")
            if res.get("unresolved"):
                md(C.issues_box(res["unresolved"]))
            if res.get("stats"):
                with st.expander("확인한 과거 사례"):
                    md(C.base_rate_table(res["stats"], palette))
                    md(C.similar_table(res.get("similar") or [], palette))
        _record()
        return

    facts, sources = res["facts"], res.get("sources") or {}
    fc, stats, q = res["forecast"], res["stats"], res["query_event"]
    news = res.get("news_analysis") or {}
    counter = (res.get("critique") or {}).get("counter_case") or {}
    report = res["report"]

    if report.get("saved") is False:
        st.warning("전망 기록을 저장하지 못했습니다. 필요한 경우 아래에서 보고서를 내려받으세요.")

    def refs(text):
        return C.render_refs(text, facts, sources)

    def factors(title, rows):
        return (f'<div class="ml-card"><div class="ml-h">{title}</div>'
                f'{C.factor_list(rows, facts, sources)}</div>')

    md(f'<div class="ml-card result-head"><div class="ml-sub">{C.query_line(q)}</div>'
       f'<h2>{refs(report.get("headline", ""))}</h2>'
       f'<div class="ml-li">{refs(report.get("summary", ""))}</div></div>')
    md(C.kpi_cards(fc, stats))
    if stats.get("level", 0) >= 3:
        st.warning("같은 방향의 과거 사례가 부족해 반대 방향의 사건도 포함했습니다. 통계는 참고용입니다.")
    st.caption("시장 대비 성과(CAR)는 종목과 미국 시장(SPY)의 하루 수익률 차이를 더한 값입니다. 주가가 올라도 시장보다 적게 오르면 음수가 됩니다.")
    with st.container(horizontal=True):
        _download(res, palette)
        _record()
    left, right = st.columns([1.1, 1], gap="medium")
    with left:
        md('<div class="ml-h">어떤 일이 있었나요?</div>'
           f'<div class="ml-li">{C.esc(news.get("summary_ko", ""))}</div>'
           + "".join(f'<div class="ml-li">• {C.esc(k)}</div>' for k in news.get("key_points", [])))
        md('<div class="ml-h">전망이 빗나갈 수 있는 이유</div>'
           + C.factor_list((counter.get("arguments") or [])[:2], facts, sources))
    with right:
        st.plotly_chart(charts.mean_bars(stats, palette=palette), config={"displayModeBar": False})

    with st.expander("비슷한 사건과 기간별 성과"):
        st.caption(C.level_note(stats))
        md(C.base_rate_table(stats, palette))
        if q["event_type"] == "fomc":
            mk = next((f for f in facts.values() if f["key"] == "mkt5"), None)
            if mk:
                st.caption(f"같은 기간 시장 자체의 평균 수익률은 {mk['display']}입니다. 금리 발표는 시장 전체에 영향을 줍니다.")
        st.plotly_chart(charts.car_path(res.get("similar") or [], res.get("actual_outcome"), palette=palette),
                        config={"displayModeBar": False})
        md(C.similar_table(res.get("similar") or [], palette))
        act = res.get("actual_outcome") or {}
        if act:
            cells = "　".join(
                f"{k}거래일 <b>{C.fmt_pct(act.get(f'car{k}'))}</b>" for k in config.HORIZONS
            )
            md(f'<div class="ml-h">발표 후 실제 성과</div><div class="ml-li">{cells}</div>'
               f'<div class="ml-sub">{C.esc(act.get("available_through", ""))}까지 · 전망을 만들 때 제외한 수치입니다.</div>')

    with st.expander("전망의 근거와 반대 의견"):
        md(f'<div class="ml-li">{refs(fc.get("base_rate_text", ""))}</div>'
           f'<div class="ml-li">{refs((fc.get("lean_reason") or {}).get("text", ""))}</div>')
        up, down = st.columns(2)
        with up:
            md(factors("시장을 앞설 가능성", fc.get("bull_factors")))
        with down:
            md(factors("시장을 밑돌 위험", fc.get("bear_factors")))
        md('<div class="ml-h">상황이 달라진다면</div>'
           + C.scenario_cards(fc.get("scenarios"), facts, sources, len(sources)))
        md(factors("반대 의견", counter.get("arguments")))
        md(factors("과거와 달라진 시장 환경", counter.get("regime_differences")))
        examples = res.get("counterexamples") or []
        if examples:
            md('<div class="ml-sub">평균과 반대로 움직인 사례　'
               + C.esc(", ".join(f"{c['t0']} {c['label']}" for c in examples)) + "</div>")
        for line in limitations(res):
            md(f'<div class="ml-li">• {C.esc(line)}</div>')

    with st.expander("기사 출처와 최근 종가"):
        md(C.sources_panel(sources))
        if store is not None and q["ticker"] in store.wide:
            px = store.wide[q["ticker"]].dropna()
            if len(px) > 1 and px.iloc[-2] != 0:
                md(C.ticker_header(q["ticker"], float(px.iloc[-1]), float(px.iloc[-1] / px.iloc[-2] - 1),
                                   px.index[-1].strftime("%Y-%m-%d")))
                st.caption("가장 최근 거래일의 수정종가와 전일 대비 등락률입니다.")
    # 브라우저의 기본 details 요소를 쓰면 F 번호를 눌러 해당 표 행으로 바로 이동할 수 있다.
    md('<details class="fact-list"><summary>계산 근거 · F 번호로 찾기</summary>'
       + C.facts_table(facts) + '</details>')
    md(f'<div class="ml-disc">{C.esc(config.DISCLAIMER)}</div>')


def explorer(store, palette):
    if store is None:
        st.info("데이터를 먼저 구축하세요.")
    else:
        pal = palette
        e1, e2, e3 = st.columns(3)
        etype = e1.selectbox(
            "사건 유형",
            ["export_control", "fomc", "earnings"],
            format_func=lambda x: {
                "export_control": "반도체 수출 규제",
                "fomc": "FOMC",
                "earnings": "실적 발표",
            }[x],
        )
        etk = e2.selectbox("종목(수익률 기준)", config.TICKERS, key="exp_tk")
        span = e3.radio("기간", ["1Y", "2Y", "5Y", "MAX"], index=3, horizontal=True)
        ev = store.events[store.events["event_type"] == etype]
        er = store.returns[store.returns["ticker"] == etk].merge(
            ev[
                [
                    "event_id",
                    "title",
                    "attrs",
                    "session",
                    "time_known",
                    "source_url",
                    "event_type",
                ]
            ],
            on="event_id",
        )
        if span != "MAX":
            cutoff = (store.cal.last() - pd.DateOffset(years=int(span[0]))).strftime(
                "%Y-%m-%d"
            )
            er = er[er["t0"] >= cutoff]
        from src.agents.common import badge_value

        recs = [
            {
                "t0": r["t0"],
                "title": r["title"],
                "badge": badge_value(r["event_type"], r["attrs"]),
                "car1": r["car1"],
                "car5": r["car5"],
                "car20": r["car20"],
                "overlap5": r["overlap5"],
                "time_known": r["time_known"],
                "source_url": r["source_url"],
                "ret_ticker": "",
            }
            for _, r in er.sort_values("t0", ascending=False).iterrows()
        ]
        st.caption(f"해당 사건 {len(recs)}건" + (
            " · 수출 규제는 공식 발표와 관련 보도를 함께 사용합니다." if etype == "export_control" else ""
        ))
        if recs:
            import plotly.graph_objects as go

            dfp = pd.DataFrame(recs).sort_values("t0")
            colors = [
                f"rgb({'240,68,82' if pal == 'kr' else '16,185,129'})"
                if (v or 0) > 0
                else f"rgb({'49,130,246' if pal == 'kr' else '239,68,68'})"
                for v in dfp["car5"]
            ]
            fig = go.Figure(
                go.Bar(
                    x=pd.to_datetime(dfp["t0"]),
                    y=dfp["car5"],
                    marker_color=colors,
                    text=dfp["title"],
                    width=1000 * 3600 * 24 * 12,
                    textposition="none",
                    hovertemplate="%{x}<br>%{text}<br>CAR5 %{y:+.2%}<extra></extra>",
                )
            )
            st.plotly_chart(
                charts._layout(fig, f"{etk} — 사건별 CAR5", height=280),
                config={"displayModeBar": False},
            )
        md(C.similar_table(recs, pal))


# ====================================================================== 탭3 백테스트


def backtest():
    path = config.BACKTEST_CSV
    if not path.exists() and not config.IS_SYNTHETIC:
        path = config.ROOT / "docs" / "backtest_snapshot.csv"
    try:
        bt = pd.read_csv(path)
    except (OSError, ValueError, pd.errors.ParserError):
        bt = pd.DataFrame()
    if bt.empty or not {"구분", "비교 수", "사건 수", "예측 수", "커버리지", "MARKET LENS 적중률",
                        "95% CI 하한", "95% CI 상한", "기준: 항상 상승", "기준: 모멘텀", "기준: 무작위"} <= set(bt.columns) or "전체" not in bt["구분"].values:
        st.info("python scripts/run_backtest.py 실행 후 결과를 확인하세요.")
        return
    r = bt[bt["구분"] == "전체"].iloc[0]
    metrics(
        [
            ("검사한 사례", r["사건 수"]),
            ("예측한 사례", r["예측 수"]),
            ("예측한 비율", f"{r['커버리지']:.1%}"),
            ("방향 적중률", f"{r['MARKET LENS 적중률']:.1%}"),
            ("95% 신뢰구간", f"{r['95% CI 하한']:.1%} ~ {r['95% CI 상한']:.1%}"),
        ]
    )
    left, right = st.columns([1.3, 1], gap="large")
    with left:
        st.plotly_chart(charts.backtest_bars(bt), config={"displayModeBar": False})
    with right:
        st.markdown("#### 어떻게 읽어야 하나요?")
        st.write(
            f"과거 {r['사건 수']}건 가운데 방향을 예측한 사례는 {r['예측 수']}건입니다. 세 방법은 같은 {r['비교 수']}건에서 비교했습니다."
        )
        st.write(
            "종목이 5거래일 동안 시장을 앞설지 예측했습니다. 과거 사례가 5건보다 적거나 시장과의 평균 차이가 0.5%p 미만이면 판단을 미뤘습니다."
        )
        st.caption(
            "같은 사건도 종목별로 따로 셌습니다. 이 결과만으로 다른 방법보다 뛰어나다고 판단할 수 없습니다. AI 답변의 정확도를 측정한 값도 아닙니다."
        )
    st.markdown("#### 사건 유형별 비교")
    bt["구분"] = bt["구분"].replace(
        {"earnings": "실적 발표", "export_control": "수출 규제", "fomc": "FOMC"}
    )
    for col in bt.columns[4:]:
        bt[col] = bt[col].map(lambda x: "—" if pd.isna(x) else f"{x:.1%}")
    st.dataframe(bt, hide_index=True, width="stretch")
    st.caption(
        "제공 DB로 재계산한 배포 스냅샷"
        if path.parent.name == "docs"
        else "로컬 백테스트 결과 · " + path.name
    )


def system():
    st.graphviz_chart(G.DOT)
    roles = pd.DataFrame(
        [
            [
                "① 뉴스 수집·분석",
                "LLM",
                "사건 유형·종목·속성 분류, 한국어 요약. 사건 DB와 맞으면 T0·속성은 DB 값 사용",
            ],
            [
                "② 과거 사건 분석",
                "코드",
                "유사 사건 검색(L0→L3 자동 확장), CAR1·5·20 집계, 신뢰도 라벨, Fact 등록",
            ],
            ["③ 전망 분석", "LLM", "기저율 + 조건부 시나리오. 숫자는 [F#]로만 인용"],
            [
                "④ 검증(악마의 변호인)",
                "코드+LLM",
                "C1~C9 결정론적 체크 + 반대 논거. 재작성(최대 2회)·재검색 판단",
            ],
            [
                "⑤ 보고서 생성",
                "코드+LLM",
                "11개 섹션 보고서, Fact·출처 칩, HTML 다운로드",
            ],
        ],
        columns=["에이전트", "주체", "역할"],
    )
    st.dataframe(roles, hide_index=True)
    st.dataframe(
        pd.DataFrame(
            [[k, v] for k, v in CHECK_NAMES.items()], columns=["체크", "내용"]
        ),
        hide_index=True,
    )
    with st.expander("LangGraph mermaid"):
        st.code(G.mermaid() or "(mermaid 생성 실패)", language="text")
