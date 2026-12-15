"""뉴스 선택, 섹터별 조건과 실제 가격 이력을 연결한다."""

from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

import streamlit as st

import config
from src import scenarios
from src.briefing import feeds, pipeline, sectors, storage
from src.ui import reactions
from src.ui.dashboard import KST, html, pill, stamp

ET = ZoneInfo("America/New_York")


def profile_editor():
    profile = storage.load_profile()
    with st.form("profile_24"):
        tracked = st.multiselect("관심 종목", list(dict.fromkeys([*config.TICKERS, *profile.tickers])),
                                 default=profile.tickers, accept_new_options=True)
        interests = st.multiselect("관심 섹터", sectors.SECTORS,
                                   default=[s for s in profile.sectors if s in sectors.SECTORS])
        names = st.text_input("추가 관심 기업명 · 쉼표로 구분", ", ".join(profile.companies))
        if st.form_submit_button("프로필 저장"):
            profile = storage.Profile(tickers=list(dict.fromkeys(t.upper().strip() for t in tracked if t.strip())),
                                      sectors=interests, companies=[n.strip() for n in names.split(",") if n.strip()])
            storage.save_profile(profile)
            st.success("이 웹 서버의 관심 설정을 저장했습니다.")
    st.caption("웹 서버의 로컬 프로필은 사용자별로 분리되지 않습니다. 개인 보유 정보는 입력하지 마세요. 단체방 알림 설정은 별개입니다.")
    return profile


def fetch_items():
    manual = st.button("지금 뉴스 수집")
    with st.spinner("공개 피드의 새 기사를 확인합니다."):
        if not feeds.refresh(manual=manual) and manual:
            st.caption("최근 5분 내에 수집을 시도해 저장한 결과를 사용합니다.")
    cache = feeds.active_cache()
    with st.expander("출처별 수집 기록"):
        st.caption("라이브 연결 중 10분마다 트렌드를 갱신합니다. 웹과 Telegram의 수집 기록은 별도입니다.")
        for name, row in cache.items():
            last = stamp(feeds.utc(row["succeeded"])) if row["succeeded"] else "없음"
            st.text(f"{name} · {row['status']} · 마지막 성공 {last}")
    return cache


def market_button(card, demo):
    if not card["targets"]:
        st.caption(
            "확인된 시장 사건 또는 연결할 관심 종목이 없습니다."
        )
        return
    key = card["key"]
    targets = card["targets"]
    if demo:
        try:
            saved = scenarios.by_id(card["scenario"])
        except (KeyError, ValueError, OSError):
            st.warning("시연 자료가 없습니다. 다른 기사를 선택해 주세요.")
            return
        if saved["ticker"] not in targets:
            st.caption("이 관심 종목에 맞는 시연 자료가 없습니다.")
            return
        targets = [saved["ticker"]]
    if len(targets) == 1:
        tk = targets[0]
        st.caption(f"{tk} · {config.COMPANY_NAMES[tk]}의 과거 반응을 비교합니다.")
    else:
        tk = st.selectbox("분석할 종목", targets, key="tk" + key)
    if not demo:
        st.caption(
            "원문을 먼저 확인하세요. 분석 시 기사 정보와 종목을 AI에 보내며 비용이 발생할 수 있습니다."
        )
        date = st.date_input(
            "발표일 · 미국 동부 기준",
            value=None,
            max_value=datetime.now(ET).date(),
            key="dt" + key,
        )
        confirmed = st.checkbox(
            "실제 발표와 해당 종목의 관련성을 원문에서 확인했습니다", key="ok" + key
        )
    if st.button(
        "시장 분석 실행",
        key="go" + key,
        type="primary",
        disabled=not demo and not (date and confirmed),
    ):
        if demo:
            inp = scenarios.to_inputs(saved)
        else:
            article = {
                k: card.get(k, "") for k in ("title", "summary", "source", "url")
            }
            article["published_at"] = date.isoformat()
            inp = {
                "news": [article],
                "ticker": tk,
                "t0_hint": date.isoformat(),
                "scenario": "briefing/" + card["event"],
            }
        st.session_state["brief_input"] = inp
        st.rerun()


def _clear():
    for k in ("trend_sector", "trend_keys", "highlight_article", "article_missing", "expanded_story"):
        st.session_state.pop(k, None)
    st.session_state["filter"] = "전체"
    st.session_state["story_page"] = 1
    st.session_state["news_day"] = None
    st.session_state["sector_filter"] = "전체 섹터"


def _mark(key, flag):
    storage.mark(key, flag)


def _toggle(key):
    state = st.session_state
    state["expanded_story"] = None if state.get("expanded_story") == key else key


def _date(card):
    value = card.get("published_at_utc")
    if not value:
        return None
    when = datetime.fromisoformat(value)
    return when.astimezone(KST).date() if when.tzinfo else when.date()


def _details(card, demo):
    st.markdown("#### 기사 근거와 영향 가정")
    st.caption(f"{card['evidence_scope']} · 전문과 수치의 확인 범위는 원문을 참고하세요.")
    st.text(card["title"])
    if card.get("summary"):
        st.text(card["summary"])
    if card["mentioned"]:
        st.text("제목·요약에 명시된 종목 · " + ", ".join(card["mentioned"]))
    for path in card["paths"]:
        html(f"""<div class="analysis">
        <b>{escape(path['sector'])}　·　{path['direct']}　·　{path['direction']}</b>
        <div class="meta">{path['horizon']} ｜ {path['channel']}</div>
        <div class="desc">{escape(path['reason'])}</div>
        <div>달라질 조건　{escape(path['condition'])}</div>
        <span class="green">다음 확인　{escape(path['indicator'])}</span></div>""")
    if not card["paths"]:
        st.info("산업 경로를 뒷받침할 단서가 부족합니다.")
    for ticker, link in card["links"].items():
        st.text(f"{ticker} · {link}")
    st.caption("중요도 근거　" + "　/　".join(card["reasons"]))
    if demo:
        st.caption("예시 기사입니다. 아래 주가 비교에는 저장된 실제 가격만 사용합니다.")
    reactions.show(card)


def show_card(card, feedback, demo):
    key = card["key"]
    state = feedback.get(key)
    selected = st.session_state.get("expanded_story") == key
    when = stamp(card.get("published_at_utc"))
    if card.get("seen_at_utc") and not card.get("published_at_utc"):
        when = "발행 시각 미상 · 색인 " + stamp(card["seen_at_utc"])
    topics = "　·　".join(card["sectors"]) or "분야 판단 보류"
    reason = card["paths"][0]["reason"] if card["paths"] else "구체적인 사업 영향을 판단할 근거가 부족합니다."
    link = next((f"{tk}　{value}" for tk, value in card["links"].items()), "직접 연결할 관심 종목이 확인되지 않았습니다.")
    with st.container(border=True):
        html(f"""<div class="line">{pill(card)}
            <small>{escape(card.get('source') or '출처 미상')} · {when} {'· 읽음' if state=='read' else ''}</small></div>
            <h3 class="lead">{escape(card['fact'])}</h3><span class="green">{topics}</span>
            <div class="desc">{escape(reason)}</div><div class="meta">{escape(link)}</div>""")
        with st.container(horizontal=True, gap="small"):
            st.button("상세 닫기" if selected else "영향과 과거 반응", key="detail_" + key,
                      on_click=_toggle, args=(key,), type="primary")
            if feeds.safe_url(card.get("url") or ""):
                st.link_button("원문", card["url"])
            if state != "hidden":
                st.button("읽음 취소" if state == "read" else "읽음", key="read_" + key,
                          on_click=_mark, args=(key, None if state == "read" else "read"))
            st.button("숨김 해제" if state == "hidden" else "숨김", key="hide_" + key,
                      on_click=_mark, args=(key, None if state == "hidden" else "hidden"))
        if selected:
            _details(card, demo)
        if card["targets"]:
            market_button(card, demo)


def briefing(cards, feedback, demo):
    st.subheader("테크·시장 브리핑")
    st.caption("뉴스 중요도는 관심도·기업 영향·시장 파급력·출처·최신성·교차 확인을 합산합니다. 보도량이나 주가 상승 확률과 다릅니다.")
    state = st.session_state
    trend = state.get("trend_sector")
    focus = state.get("highlight_article")
    if trend or focus or state.get("article_missing"):
        if state.get("article_missing"):
            st.info("웹 캐시에 해당 기사가 없습니다. Telegram 원문 링크를 확인하세요. 라이브 모드에서 수집 결과를 다시 확인할 수 있습니다.")
        if trend:
            st.markdown(f"**{trend} · 최근 사건**")
        if focus:
            st.caption("선택한 기사")
        st.button("필터 해제", on_click=_clear)
        selected = pipeline.filtered(cards, "전체", feedback)
        if trend:
            selected = [c for c in selected if c["group_keys"] & state["trend_keys"]]
            if selected and "expanded_story" not in state:
                state["expanded_story"] = selected[0]["key"]
        if focus:
            selected = [c for c in selected if c["key"] == focus]
    else:
        choice = st.pills("기사 필터", pipeline.FILTERS, default="전체", key="filter") or "전체"
        col1, col2, clear = st.columns([2, 2, 1], vertical_alignment="bottom")
        group = col1.selectbox("섹터 선택", ("전체 섹터", *sectors.SECTORS), key="sector_filter")
        day = col2.date_input("발행일 · KST", value=None, key="news_day")
        clear.button("필터 해제", on_click=_clear)
        selected = [c for c in pipeline.filtered(cards, choice, feedback)
                    if (group == "전체 섹터" or group in c["sectors"]) and (not day or _date(c) == day)]
    if not selected:
        st.info("아직 수집한 뉴스가 없습니다." if not cards and not demo and not feeds.active_cache()
                else "이 조건에 맞는 기사가 없습니다. 필터나 관심 종목을 확인하세요.")
        return
    pages = (len(selected) + 5) // 6
    if pages > 1:
        if state.get("story_page", 1) > pages:
            state["story_page"] = 1
        page = st.number_input("페이지", 1, pages, key="story_page")
    else:
        page = 1
    st.caption(f"고유 사건 {len(selected)}건 · 중요도순 · {page}/{pages}페이지")
    for card in selected[(page-1)*6:page*6]:
        show_card(card, feedback, demo)


def demos():
    st.subheader("시연실")
    st.caption("가상의 뉴스와 저장된 시나리오만 사용합니다. 실제 발송과 유료 모델 요청은 없습니다.")
    st.markdown("**산업 경로부터 과거 반응까지**")
    st.write("브리핑에서 금리 결정을 선택해 동일 조건의 실제 과거 수익률과 제외 근거를 확인하세요.")
    for label, code in (("NVDA 분석으로 연결", "nvda_remote_access"), ("오류 주입 후 실행", "nvda_remote_access_inject")):
        if st.button(label):
            inp = scenarios.to_inputs(scenarios.by_id(code))
            inp["pacing"] = code.endswith("inject")
            st.session_state["brief_input"] = inp
            st.rerun()
    st.caption("오류 주입은 검증기가 잘못된 근거와 숫자를 감지하고 전망을 재작성하는 경로를 보여줍니다.")
    st.write("AI 종목 분석에서는 저장된 6개 시나리오를 모두 선택할 수 있습니다.")
