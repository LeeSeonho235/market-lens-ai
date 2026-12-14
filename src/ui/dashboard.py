"""공개 기사와 시세를 안전하게 HTML로 표시한다."""

import base64
import re
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

import streamlit as st

import config

KST = ZoneInfo("Asia/Seoul")
ICONS = [
    "M4 4h14v16H4z M18 8h3v10q0 2-3 2 M8 8h6 M8 12h6 M8 16h3",
    "M12 3a4 4 0 1 0 .01 0 M4 21v-2a8 5 0 0 1 16 0v2",
    "M12 3 2 20h20L12 3 M12 9v5 M12 17v.1",
    "M2 6h8l2 2h10v12H2z",
    "M3 19h18 M5 15l5-6 4 3 6-8 M15 4h5v5",
]


def _vector(match):
    svg = (
        match[0]
        .replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ')
        .replace("currentColor", "#8fa1b8")
        .replace("var(--accent)", "#51dec3")
        .replace("var(--up)", "#38ce9a")
        .replace("var(--down)", "#ff7780")
    )
    label = re.search(r'aria-label="([^"]+)"', svg)
    return (
        '<img class="'
        + ("area" if 'class="area"' in svg else "mini")
        + '" alt="'
        + (escape(label[1]) if label else "")
        + '" src="data:image/svg+xml;base64,'
        + base64.b64encode(svg.encode()).decode()
        + '">'
    )


def html(content):
    content = re.sub(r"<svg .*?</svg>", _vector, content, flags=re.DOTALL)
    st.html('<div class="lens">' + content + "</div>")


def stamp(value):
    if not value:
        return "미상"
    if len(value) == 10:
        return value
    return datetime.fromisoformat(value).astimezone(KST).strftime("%m.%d %H:%M KST")


def brand(mode, provider, model, store, cache, profile):
    demo = mode == "demo"
    stamp_text = str(store.cal.last().date()) if store else "미상"
    last = max((r["succeeded"] or 0 for r in cache.values()), default=0)
    ok = sum(r["status"].startswith("성공") for r in cache.values())
    status = (
        ("로컬 데이터" if store else "시장 DB 없음")
        if demo
        else f"공급자 {ok}/{len(cache)} 성공"
        if cache
        else "첫 수집 전"
    )
    time_text = (
        f"가격 기준 {stamp_text}"
        if demo or not last
        else datetime.fromtimestamp(last, KST).strftime("뉴스 갱신 %m.%d %H:%M KST")
    )
    llm = (
        "모의 LLM"
        if provider == "mock"
        else escape(provider) + (" 캐시 전용" if demo else " · " + escape(model))
    )
    html(f"""<div class="line"><div class="brand"><svg viewBox="0 0 36 36" fill="none" aria-hidden="true"><rect x="1" y="1" width="34" height="34" rx="10" fill="#50dfc4"/><path d="M7 24V12l7 8 7-11v14l8-10" stroke="#09201f" stroke-width="3.1" stroke-linejoin="round"/></svg><span>MARKET LENS <span class="green">AI</span></span></div>
    <div class="status"><span class="tag"><i class="dot"></i>{"DEMO" if demo else "LIVE"}</span><span>{status} · {llm}</span><span>{time_text}</span><span>내 프로필 · {len(profile.projects)}개 프로젝트</span></div></div>""")


def metrics(entries, icons=False):
    rows = ""
    for i, (label, value) in enumerate(entries):
        icon = (
            f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"><path d="{ICONS[i]}"/></svg>'
            if icons
            else ""
        )
        tone = "amber" if label == "우선 확인" else "green" if i == 1 else ""
        rows += f'<div class="measure"><span>{icon}{escape(label)}</span><strong class="{tone}">{escape(str(value))}</strong></div>'
    html(f'<div class="metricset">{rows}</div>')


def pill(card):
    level = card["priority"]
    return f'<span class="tag {level}">{level} · {escape(card["kind"])}</span>'


def summary(card):
    if card.get("summary_ko"):
        return card["summary_ko"]
    if card.get("provider") == "example":
        return card.get("summary") or "사용자가 입력한 가상 공지입니다."
    if card.get("tag"):
        return f"{card['package']}의 {card['tag']} 릴리스입니다. {card['kind']} 관련 변경은 원문에서 확인하세요."
    topic = ", ".join(card["tickers"] or card["tools"]) or card["source"]
    return f"{topic} 관련 {card['kind']} 소식입니다. 제목 기준으로 분류했으며 세부 내용은 원문 확인이 필요합니다."


def plot(px, large=False):
    series = px.tail(60 if large else 30)
    lo, hi = series.min(), series.max()
    pts = [
        (
            i * 320 / (len(series) - 1),
            94 - 88 * (v - lo) / (hi - lo) if hi != lo else 50,
        )
        for i, v in enumerate(series)
    ]
    coords = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
    color = (
        "var(--accent)"
        if large
        else "var(--up)"
        if px.iloc[-1] >= px.iloc[-2]
        else "var(--down)"
    )
    extra = ""
    if large:
        extra = "".join(
            f'<path d="M0 {y}H320" stroke="#2d3841" stroke-dasharray="3 4"/>'
            for y in (10, 50, 90)
        )
        extra += (
            f'<polygon points="0,100 {coords} 320,100" fill="#44daba" opacity=".09"/>'
        )
    return f'<svg class="{"area" if large else "mini"}" preserveAspectRatio="none" viewBox="0 0 320 100" role="img" aria-label="{len(series)}거래일 수정종가 추이">{extra}<polyline fill="none" stroke="{color}" stroke-width="{2.1 if large else 1.55}" vector-effect="non-scaling-stroke" points="{coords}"/></svg>'


def watchlist(store, profile):
    if not store or not profile.tickers:
        st.info("시장 데이터와 관심 종목을 확인하세요.")
        return
    rows = ""
    for i, tk in enumerate(profile.tickers):
        if tk not in store.wide:
            continue
        px = store.wide[tk].dropna()
        if len(px) < 2:
            continue
        diff = px.iloc[-1] / px.iloc[-2] - 1
        price = "$" + f"{px.iloc[-1]:,.2f}"
        change = f'<b class="{"ml-up" if diff >= 0 else "ml-down"}">{diff:+.2%}</b>'
        if i == 0:
            rows += f"""<div class="line" style="margin-top:16px"><b>{escape(tk)}　<span class="muted">{escape(config.COMPANY_NAMES[tk])}</span></b><small>최근 60거래일</small></div>
            <div class="line"><span class="price">{price}</span>{change}</div>{plot(px, True)}
            <div class="line" style="margin:5px 0 14px"><small>{px.tail(60).index[0]:%m.%d}</small><small>{px.index[-1]:%Y.%m.%d}</small></div>"""
        else:
            rows += f'<div class="row stock"><b>{escape(tk)}</b>{plot(px)}<div style="text-align:right">{price}<br>{change}</div></div>'
    return f'<div class="board"><div class="line"><span class="section">관심 종목</span><small>USD · 전일 대비</small></div>{rows}<div class="meta">수정종가 기준 · 소형 차트 30거래일</div></div>'


def navigate(target):
    st.session_state["nav"] = target


def overview(store, profile, mode, items, cards, feedback, label, cache):
    demo = mode == "demo"
    notices = [
        c
        for c in cards
        if c["evidence"] or c["kind"] in ("지원 변경", "장애", "요금·한도")
    ]
    projects = {
        p
        for c in cards
        for p in c["projects"]
        if not c["evidence"] or c["evidence"]["affected"] is not False
    }
    if any(ev["affected"] is not False for c in cards for ev in c["evidences"]):
        projects.add(label)
    html(
        '<div class="line"><span class="section">오늘의 브리핑</span><small>'
        + (
            "시연용 가상 공지와 과거 사건 · 실시간 수집 꺼짐"
            if demo
            else "공개 피드 · 지난 성공 캐시 포함"
        )
        + "</small></div>"
    )
    metrics(
        [
            (
                "시연 뉴스" if demo else "신규 수집",
                len(items) if demo else st.session_state.get("new_count", "—"),
            ),
            ("나와 관련된 뉴스", len(cards)),
            ("우선 확인", sum(c["priority"] == "P0" for c in cards)),
            ("영향 후보 프로젝트", len(projects)),
            ("시장 분석 가능", sum(bool(c["targets"]) for c in cards)),
        ],
        True,
    )
    main, side = st.columns([1.95, 1], gap="medium")
    with main:
        if cards:
            lead = cards[0]
            ev = lead["evidence"]
            relation = ", ".join(lead["projects"]) or (label if ev else "관심 분야")
            market = ", ".join(lead["targets"]) or "분석 보류"
            detail = escape(lead["interpretation"])
            if ev:
                detail = (
                    escape(
                        f"{ev['package']} {ev['installed'] or ev['pinned'] or '버전 미상'} · "
                        + (ev["calls"][0] if ev["calls"] else "호출 위치 미확인")
                    )
                    + "<br>"
                    + detail
                )
            html(f"""<div class="board">
            <div class="line"><span class="caps">01　/　TOP STORY</span><small>{escape(lead["trust"])}　 {pill(lead)}</small></div>
            <div class="lead">{escape(lead["title"])}</div><div class="desc">{escape(summary(lead))}</div>
            <div class="analysis"><b class="green">개인 영향　</b>{escape(relation)}<div class="desc">{detail}</div>{escape(lead["todo"])}</div>
            <div class="divider"></div><div style="margin-top:12px"><b>시장 영향　{escape(market)}</b>　<small>{escape(lead["hold"] or "유사 사건과 반례를 비교할 수 있습니다.")}</small></div></div>""")
            with st.container(horizontal=True):
                st.button(
                    "프로젝트 근거 보기",
                    type="primary",
                    on_click=navigate,
                    args=("프로젝트 영향",),
                )
                st.button("브리핑 전체 보기", on_click=navigate, args=("테크 브리핑",))
                if any(c["targets"] for c in cards):
                    st.button("금융 연결 기사", on_click=open_finance)
            others = "".join(
                f"""<div class="summaryrow"><span class="number">0{i}</span><div><div class="headline">{escape(c.get("summary_ko") or c["title"])}</div><small>{escape(c["source"])} · {escape(c["why"][0])}{" · 읽음" if feedback.get(c["key"]) == "read" else ""}</small></div>{pill(c)}</div>"""
                for i, c in enumerate(cards[1:5], 2)
            )
            if others:
                html(
                    f'<div class="board"><div class="line" style="margin-bottom:12px"><span class="section">주요 뉴스</span><span class="caps">TOP 5</span></div>{others}</div>'
                )
        else:
            st.info(
                "표시할 소식이 없습니다. 테크 브리핑에서 뉴스 수집과 프로필을 확인하세요."
            )
            st.button("테크 브리핑 열기", on_click=navigate, args=("테크 브리핑",))
    with side:
        board = watchlist(store, profile) or ""
        changes = (
            "".join(f'<div class="row">{escape(c["title"])}</div>' for c in notices[:3])
            or '<div class="row">해당 공지 없음</div>'
        )
        recent = (
            "".join(
                f'<div class="row">{escape(t)}</div>'
                for t in st.session_state.get("recent", [])[:3]
            )
            or '<div class="row muted">이 세션의 실행 기록이 없습니다.</div>'
        )
        state = (
            "로컬 시나리오 · 모의 기사"
            if demo
            else " · ".join(name + " " + row["status"] for name, row in cache.items())
            or "수집 전"
        )
        html(
            board
            + f"""<div class="board"><div class="section" style="margin-bottom:10px">기술 변경 공지</div>{changes}</div>
        <div class="board"><div class="section" style="margin-bottom:10px">최근 에이전트 실행</div>{recent}</div>
        <div class="meta">뉴스 출처　{escape(state)}<br>시장 출처　SQLite · {len(store.events) if store else "—"}건의 사건과 수정종가</div>"""
        )


def open_finance():
    st.session_state["filter"] = "금융 분석 가능"
    navigate("테크 브리핑")
