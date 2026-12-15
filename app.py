"""MARKET LENS AI · 단일 사용자 대시보드."""

import hashlib
import json
import sqlite3
import time
from datetime import datetime

import pandas as pd
import streamlit as st

import config
from src import db
from src.agents import graph
from src.analysis.datastore import get_store
from src.briefing import feeds, pipeline, storage
from src.llm.client import provider_and_model
from src.ui import briefing as B
from src.ui import calendar_view, monitor, trend_bar
from src.ui import dashboard as D
from src.ui import market as M
from src.ui.style import css

st.set_page_config(
    page_title="MARKET LENS AI", layout="wide", initial_sidebar_state="collapsed"
)


@st.cache_resource(show_spinner=False)
def load_store():
    db.use_app_copy()
    return get_store()


def execute(inp, mode):
    state = graph.initial_state(
        inp["news"],
        inp["ticker"],
        mode=mode,
        scenario=inp["scenario"],
        t0_hint=inp.get("t0_hint"),
        inject_error=inp.get("inject_error", False),
    )
    fingerprint = hashlib.sha256(
        json.dumps(
            [
                provider_and_model(),
                mode,
                inp["news"],
                inp["ticker"],
                state["query_t0_hint"],
                state["inject_error"],
                inp["scenario"] if inp["scenario"].startswith("briefing/") else "",
            ],
            sort_keys=True,
        ).encode()
    ).hexdigest()
    history = st.session_state.setdefault("history", {})
    if fingerprint in history:
        st.session_state["result"] = history[fingerprint]
        st.session_state["reused"] = True
    else:
        live = st.empty()

        def started(node, acc):
            live.html(monitor.timeline(acc["trace"], node))

        for node, _, acc in graph.stream(state, on_start=started):
            live.html(monitor.timeline(acc["trace"]))
            if inp.get("pacing"):
                time.sleep(0.6)
        graph.save_run(acc)
        st.session_state["result"] = acc
        st.session_state["reused"] = False
        if acc.get("status") == "ok" and acc.get("report"):
            if len(history) >= 12:
                history.pop(next(iter(history)))
            history[fingerprint] = acc
        recent = st.session_state.setdefault("recent", [])
        status = {"ok": "완료", "error": "실패", "withheld": "보류", "out_of_scope": "분석 범위 밖"}[acc["status"]]
        recent.insert(
            0,
            f"{datetime.now(D.KST):%H:%M:%S} KST · {inp['ticker']} · {status} · {len(acc['trace'])}단계",
        )
        del recent[5:]
    st.session_state["next_tab"] = (
        "에이전트 모니터" if inp.get("inject_error") else "AI 종목 분석"
    )
    st.rerun()


try:
    store = load_store()
except (OSError, RuntimeError, ValueError, sqlite3.Error, pd.errors.DatabaseError):
    store = None
    st.error("시장 데이터를 불러오지 못했습니다. DB와 가격 파일을 확인하세요.")

header = st.empty()
if "brief_input" in st.session_state:
    D.navigate("에이전트 모니터")
if st.session_state.pop("trend_jump", False):
    for field in ("highlight_article", "article_missing", "expanded_story"):
        st.session_state.pop(field, None)
    st.session_state["story_page"] = 1
if "next_tab" in st.session_state:
    D.navigate(st.session_state.pop("next_tab"))
home, news, market, calendar_tab, more = st.tabs(
    ["홈", "테크·시장 브리핑", "AI 종목 분석", "경제 캘린더", D.MORE],
    key="nav",
    on_change="rerun",
)
with more:
    log, backtest, demos, settings = st.tabs(
        D.TOOLS, key="tool_page", on_change="rerun"
    )
with settings:
    mode_label = st.radio(
        "실행 모드",
        ["데모(캐시 재생)", "라이브(LLM 호출)"],
        disabled=config.OFFLINE_DEMO,
        horizontal=True,
    )
    demo = config.OFFLINE_DEMO or mode_label.startswith("데모")
    mode = "demo" if demo else "live"
    if config.OFFLINE_DEMO:
        st.caption(
            "오프라인 전용으로 시작했습니다. 네트워크와 유료 호출은 꺼져 있습니다."
        )
    profile = B.profile_editor()
    st.caption("관심 설정은 웹 서버에 저장됩니다. 시장 데이터와 저장 위치가 다릅니다.")
    with st.expander("텔레그램 뉴스 알림 · 24시간 모니터링"):
        st.caption("읽기 전용 안내 · 아래 값은 기본값입니다. 실제 설정과 실행 상태는 GitHub에서 확인하세요.")
        st.markdown(
            "**10분 간격** · 80점 이상 · 하루 최대 10건  \n"
            "**23시~07시** · 긴급 뉴스만 전송 (90점 이상)  \n"
            "**오전 8시 종목 리포트** · 기본 꺼짐 · 캘린더에서 설정 만들기"
        )
        st.caption("한국 시간 기준 · 긴급 뉴스와 브리핑은 하루 한도에서 제외됩니다.")
        st.write(
            "저장소 관리자가 GitHub Actions에서 알림을 켜고 관심 종목, 섹터, 제외 키워드와 "
            "긴급 전용 여부를 설정합니다. 캘린더에서 알림 설정을 만들 수 있습니다. 웹 프로필은 자동으로 전송되지 않습니다."
        )
        st.markdown(
            "[텔레그램 설정 가이드](https://github.com/LeeSeonho235/market-lens-ai/blob/main/docs/NEWS_ALERTS.md)"
            "　·　[최근 수집 및 전송 결과](https://github.com/LeeSeonho235/market-lens-ai/actions/workflows/news-alerts.yml)"
        )
    with st.expander("금융 그래프와 검증 규칙"):
        M.system()
if st.session_state.get("last_mode") != mode:
    st.session_state["last_mode"] = mode
    for name in ("result", "recent", "trend_sector", "trend_keys", "expanded_story",
                 "highlight_article", "reaction_log", "article_missing", "route_seen"):
        st.session_state.pop(name, None)
with calendar_tab:
    calendar_view.show(profile, offline=demo)
with news:
    cache = {} if demo else B.fetch_items()
    items = pipeline.examples() if demo else feeds.articles(cache)
    edition = pipeline.build(items, profile)
    feedback = storage.feedback()
    cards = pipeline.filtered(edition.cards, "전체", feedback)
    route = st.query_params.get("article")
    if route and route != st.session_state.get("route_seen"):
        from src.alerts.telegram import article_key
        from src.alerts.monitor import clean_url
        st.session_state["route_seen"] = route
        match = next((c for c in cards if not demo and any(
            article_key(clean_url(url)) == route or article_key(url) == route
            for url in c["group_urls"]
        )), None)
        if match:
            st.session_state.update(highlight_article=match["key"], expanded_story=match["key"])
        else:
            st.session_state["article_missing"] = True
        st.session_state["next_tab"] = "테크·시장 브리핑"
        st.rerun()
    B.briefing(edition.cards, feedback, demo)
with market:
    res = st.session_state.get("result")
    with st.expander("다른 사건 분석하기" if res else "분석할 사건 선택", expanded=not res):
        selected, palette = M.controls(mode, store)
    if selected:
        st.session_state["brief_input"] = selected
        st.rerun()
with header.container():
    st.session_state["view_palette"] = palette
    st.html(css(palette))
    st.html(config.ROOT / "src/ui/dashboard.css")
    D.brand(mode, *provider_and_model(), store, cache)
    trend_bar.show(items, demo)
    if config.IS_SYNTHETIC:
        st.warning("합성 데이터 모드 · 실제 시장 수치가 아닙니다.")
pending = st.session_state.pop("brief_input", None)
if pending:
    if store is None:
        st.error("시장 DB를 확인하세요.")
    else:
        with log:
            execute(pending, mode)
with home:
    D.overview(store, profile, mode, edition.items, cards, feedback, cache)
with market:
    if res and st.session_state.get("reused"):
        st.caption("같은 사건의 세션 결과 재사용 · 추가 호출 없음")
    M.show(store, mode, palette, res)
    with st.expander("종목별 과거 사건 찾아보기"):
        M.explorer(store, palette)
with log:
    monitor.show(res, edition)
with backtest:
    M.backtest()
with demos:
    if demo:
        B.demos()
    else:
        st.caption(
            "설정에서 데모 모드를 선택하세요. 라이브와 가상 시나리오는 분리됩니다."
        )
