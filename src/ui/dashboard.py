"""공개 기사와 시세를 안전하게 HTML로 표시한다."""

import base64
import re
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

import streamlit as st

import config

KST = ZoneInfo("Asia/Seoul")
MORE = "더보기"
TOOLS = ["에이전트 모니터", "백테스트", "시연실", "설정"]
TERMS = (
    ("우선 확인", "내가 쓰는 기술과 관련된 지원 종료나 장애 소식입니다. 실제 영향은 버전과 사용 방법에 따라 달라집니다."),
    ("API", "프로그램이 다른 서비스의 기능이나 데이터를 요청하는 방법입니다."),
    ("에이전트", "뉴스 분류, 과거 사례 검색, 검증 등 한 가지 역할을 맡은 처리 단계입니다."),
    ("캐시", "이미 계산해 둔 결과입니다. 같은 요청에 다시 쓸 수 있습니다."),
    ("LLM", "글을 읽고 쓰는 AI 모델입니다. 데모에서는 미리 만든 예시 답변을 보여줍니다."),
    ("신뢰도", "사례 수와 결과의 일관성을 보고 정한 등급입니다. 예측이 맞을 확률을 나타내지는 않습니다."),
    ("수정종가", "주식 분할이나 배당 등을 반영해 날짜별로 비교할 수 있게 조정한 종가입니다."),
    ("SPY", "미국 S&P 500 지수를 따라가는 펀드입니다. 여기서는 종목을 시장과 비교하는 기준입니다."),
    ("CAR5", "종목 수익률에서 SPY 수익률을 매일 빼고 5거래일 동안 더한 값입니다. 음수면 시장보다 부진했다는 뜻입니다."),
    ("기저율", "과거 비슷한 사건에서 나타난 평균과 비율입니다. 이번 결과를 보장하지 않습니다."),
    ("기준일 · T0", "사건 발표를 주가에 반영할 수 있는 첫 거래일입니다. 장 마감 후 발표라면 다음 거래일입니다."),
    ("FOMC", "미국의 기준금리 등을 결정하는 연방공개시장위원회입니다."),
    ("신뢰구간", "표본에서 추정한 평균이나 비율의 불확실성을 나타내는 범위입니다. 미래 주가의 예상 범위와는 다릅니다."),
    ("백테스트", "과거 각 시점에 알 수 있었던 정보만으로 예측한 뒤 실제 결과와 비교하는 검사입니다."),
    ("F와 S 번호", "F는 계산한 숫자의 근거, S는 기사나 공지의 출처를 가리킵니다."),
)

PRIORITY = {"P0": "우선 확인", "P1": "영향 가능", "P2": "동향", "P3": "참고"}


def headline(card):
    from src.briefing.pipeline import NOTICE

    if card.get("provider") == "example" and card["title"] == NOTICE:
        return "Pandas 4.0 미만 버전의 CSV 읽기 지원 종료"
    return card.get("summary_ko") or card["title"]


def _vector(match):
    korean = st.session_state.get("view_palette") == "kr"
    svg = (
        match[0]
        .replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ')
        .replace("currentColor", "#8fa1b8")
        .replace("var(--accent)", "#51dec3")
        .replace("var(--up)", "#ff838e" if korean else "#38ce9a")
        .replace("var(--down)", "#78adff" if korean else "#ff7780")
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


def brand(mode, provider, model, store, cache):
    demo = mode == "demo"
    date = str(store.cal.last().date()) if store else "데이터 없음"
    last = max((r["succeeded"] or 0 for r in cache.values()), default=0)
    label = "AI 응답 예시" if provider == "mock" else escape(provider) + " · 저장된 응답"
    if not demo:
        label = "AI 응답 예시" if provider == "mock" else f"{escape(provider)} · {escape(model)}"
        label += datetime.fromtimestamp(last, KST).strftime(" · 뉴스 %m.%d %H:%M") if last else " · 수집 전"
    terms = "".join(f"<div><dt>{escape(k)}</dt><dd>{escape(v)}</dd></div>" for k, v in TERMS)
    html(f"""<div class="mast">
      <div class="brand"><svg viewBox="0 0 36 36" fill="none" aria-hidden="true"><rect x="1" y="1" width="34" height="34" rx="10" fill="#50dfc4"/><path d="M7 24V12l7 8 7-11v14l8-10" stroke="#09201f" stroke-width="3.1" stroke-linejoin="round"/></svg><span>MARKET LENS <span class="green">AI</span></span></div>
      <div class="status"><span class="tag"><i class="dot"></i>{"데모" if demo else "라이브"}</span>
      <span>{label}</span><span>가격 기준 {date}</span></div>
      <details class="dictionary"><summary>용어 사전</summary><dl>{terms}</dl></details>
    </div>""")


def metrics(entries):
    rows = ""
    for i, (label, value) in enumerate(entries):
        tone = "amber" if label == "우선 확인" else "green" if i == 0 else ""
        rows += f'<div class="measure"><span>{escape(label)}</span><strong class="{tone}">{escape(str(value))}</strong></div>'
    html(f'<div class="metricset">{rows}</div>')


def pill(card):
    level = card["priority"]
    label = PRIORITY.get(level, "참고")
    return f'<span class="tag {escape(level)}">{label} · {escape(card["kind"])}</span>'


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
        st.info("더보기 → 설정에서 관심 종목을 추가하세요." if store else "시장 데이터를 확인하세요.")
        return
    rows = ""
    for tk in profile.tickers:
        if tk not in store.wide:
            continue
        px = store.wide[tk].dropna()
        if len(px) < 2 or px.iloc[-2] == 0:
            continue
        diff = px.iloc[-1] / px.iloc[-2] - 1
        price = "$" + f"{px.iloc[-1]:,.2f}"
        change = f'<b class="{"ml-up" if diff >= 0 else "ml-down"}">{diff:+.2%}</b>'
        if not rows:
            rows += f"""<div class="line" style="margin-top:16px"><b>{escape(tk)}　<span class="muted">{escape(config.COMPANY_NAMES.get(tk, tk))}</span></b><small>최근 60거래일</small></div>
            <div class="line"><span class="price">{price}</span>{change}</div>{plot(px, True)}
            <div class="line" style="margin:5px 0 14px"><small>{px.tail(60).index[0]:%m.%d}</small><small>{px.index[-1]:%Y.%m.%d}</small></div>"""
        else:
            rows += f'<div class="row stock"><b>{escape(tk)}</b>{plot(px)}<div style="text-align:right">{price}<br>{change}</div></div>'
    if not rows:
        st.info("표시할 종가가 없습니다. 더보기에서 관심 종목을 설정하세요.")
        return ""
    return f'<div class="board"><div class="line"><span class="section">관심 종목</span><small>USD · 전일 대비</small></div>{rows}<div class="meta">수정종가 기준 · 소형 차트 30거래일</div></div>'


def navigate(target):
    if target in TOOLS:
        st.session_state["tool_page"] = target
        target = MORE
    st.session_state["nav"] = target


def open_news(choice="전체"):
    st.session_state["filter"] = choice
    st.session_state["page" + choice] = 1
    navigate("테크 브리핑")


def open_notice(key):
    st.session_state["project_notice"] = key
    navigate("프로젝트 영향")


def lead_story(card, label):
    """기술 근거 전체를 반복하지 않고, 지금 확인할 이유와 다음 행동만 남긴다."""
    ev = card.get("evidence")
    title = headline(card)
    detail = card["interpretation"]
    action = card["todo"]
    if ev:
        version = ev["installed"] or ev["pinned"]
        package = ev["package"]
        if ev["affected"] is True and version:
            detail = f"{label}에서 쓰는 {package} {version} 버전이 공지에 해당합니다."
            action = "관련 기능을 실제로 쓰는지 확인한 뒤, 새 버전에서 테스트하세요."
        elif ev["affected"] is False:
            detail = f"{label}에서 확인한 {package} 버전은 공지 대상에서 벗어납니다."
    return f"""<article class="board feature">
        <div class="line">{pill(card)}<span class="meta">{escape(card["trust"])}</span></div>
        <h2 class="lead">{escape(title)}</h2>
        <div class="desc">{escape(detail)}</div>
        <div class="action"><b>확인할 일</b><span>{escape(action)}</span></div>
    </article>"""


def overview(store, profile, mode, items, cards, feedback, label, cache):
    demo = mode == "demo"
    subtitle = (f"예시 뉴스 {len(items)}건 · 저장된 시세 기준" if demo
                else "최근 수집한 뉴스와 이전에 저장한 뉴스를 함께 보여줍니다.")
    html(f'<div class="line page-title"><h1>오늘의 브리핑</h1><small>{subtitle}</small></div>')
    metrics([
        ("나와 관련된 뉴스", f"{len(cards)}건"),
        ("우선 확인", f"{sum(c['priority'] == 'P0' for c in cards)}건"),
        ("금융 분석 가능", f"{sum(bool(c['targets']) for c in cards)}건"),
    ])
    main, side = st.columns([1.8, 1], gap="medium")
    with main:
        if cards:
            lead = cards[0]
            html(lead_story(lead, label))
            with st.container(horizontal=True, gap="small"):
                if lead.get("evidences"):
                    st.button("프로젝트 근거 보기", type="primary", on_click=open_notice, args=(lead["key"],))
                st.button("브리핑 전체 보기", type="secondary" if lead.get("evidences") else "primary",
                          on_click=open_news)
                if any(c["targets"] for c in cards):
                    st.button("금융 뉴스 보기", on_click=open_news, args=("금융 분석 가능",))
            others = "".join(
                f"""<div class="summaryrow"><span class="number">{i:02d}</span><div>
                <div class="headline">{escape(headline(c))}</div>
                <small>{escape(c["source"])} · {escape(c["why"][0] if c["why"] else c["kind"])}{" · 읽음" if feedback.get(c["key"]) == "read" else ""}</small></div>
                {pill(c)}</div>"""
                for i, c in enumerate(cards[1:5], 2)
            )
            if others:
                html(f'<div class="board"><div class="section">함께 볼 소식</div>{others}</div>')
        else:
            st.info("아직 표시할 소식이 없습니다. 테크 브리핑에서 뉴스와 필터를 확인하세요.")
            st.button("테크 브리핑 열기", on_click=open_news)
    with side:
        board = watchlist(store, profile)
        if board:
            html(board)
        with st.expander("수집 현황과 최근 분석"):
            if demo:
                st.write(f"예시 뉴스 {len(items)}건 · 실시간 수집 꺼짐")
            else:
                st.write(f"이번에 새로 받은 뉴스 {st.session_state.get('new_count', '—')}건")
                for name, row in cache.items():
                    st.text(f"{name} · {row['status']}")
            if store:
                st.write(f"과거 사건 {len(store.events)}건 · 수정종가 기준")
            projects = {
                name for c in cards for name in c["projects"]
                if not c["evidence"] or c["evidence"]["affected"] is not False
            }
            if any(ev["affected"] is not False for c in cards for ev in c["evidences"]):
                projects.add(label)
            st.text("영향을 받을 수 있는 프로젝트  " + (", ".join(sorted(projects)) or "없음"))
            for line in st.session_state.get("recent", [])[:3]:
                st.text(line)
