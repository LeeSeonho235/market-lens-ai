"""Streamlit 브리핑 화면. 고정 공개 피드와 로컬 프로필의 경계를 유지한다."""

import re
import sqlite3
import zlib
from datetime import datetime
from hashlib import sha256
from html import escape
from zipfile import BadZipFile
from zoneinfo import ZoneInfo

import streamlit as st

import config
from src import scenarios
from src.briefing import feeds, impact, pipeline, project, storage
from src.data import news
from src.llm import usage
from src.llm.client import LLMError
from src.ui.dashboard import PRIORITY, headline, html, pill, stamp, summary

ET = ZoneInfo("America/New_York")


def split(text):
    return list(dict.fromkeys(word.strip() for word in text.split(",") if word.strip()))


def profile_editor():
    profile = storage.load_profile()
    with st.expander("관심사와 프로젝트 설정"):
        st.caption(
            "이 앱을 실행하는 컴퓨터에 저장합니다. 한 명이 사용하는 환경을 전제로 합니다. 항목은 쉼표로 구분하세요."
        )
        with st.form("profile"):
            a, b = st.columns(2)
            companies = a.text_input(
                "관심 기업", ", ".join(profile.companies), max_chars=300
            )
            tickers = b.multiselect(
                "관심 종목", config.TICKERS, default=profile.tickers
            )
            tools = a.text_input("사용 기술", ", ".join(profile.tools), max_chars=300)
            sectors = b.text_input(
                "관심 산업", ", ".join(profile.sectors), max_chars=300
            )
            research = a.text_input(
                "연구 분야", ", ".join(profile.research), max_chars=300
            )
            careers = b.text_input(
                "희망 직무", ", ".join(profile.careers), max_chars=300
            )
            projects = st.text_area(
                "프로젝트별 사용 기술 · 한 줄에 프로젝트명 | 기술, 기술",
                "\n".join(f"{n} | {', '.join(v)}" for n, v in profile.projects.items()),
                max_chars=2000,
            )
            if st.form_submit_button("프로필 저장", type="primary"):
                parsed = {}
                for line in projects.splitlines():
                    if not line.strip():
                        continue
                    name, sep, tags = line.partition("|")
                    if (
                        not sep
                        or not name.strip()
                        or not split(tags)
                        or name.strip() in parsed
                    ):
                        st.error(
                            "프로젝트명과 사용 기술을 | 기호로 구분하고 중복된 이름을 확인하세요."
                        )
                        break
                    parsed[name.strip()] = split(tags)
                else:
                    profile = storage.Profile(
                        companies=split(companies),
                        tickers=tickers,
                        sectors=split(sectors),
                        tools=split(tools),
                        projects=parsed,
                        research=split(research),
                        careers=split(careers),
                    )
                    storage.save_profile(profile)
                    st.success("프로필을 저장했습니다.")
    return profile


@st.cache_data(show_spinner=False, ttl=600)
def app_inventory():
    return project.scan()


def inventory_editor():
    with st.expander("다른 프로젝트 확인하기 · ZIP 업로드"):
        st.caption(
            "파일을 올리지 않으면 현재 앱을 확인합니다. ZIP 안의 코드는 실행하지 않고 "
            "이 화면을 사용하는 동안만 분석합니다. 비밀번호와 API 키는 빼 주세요."
        )
        upload = st.file_uploader(
            "프로젝트 ZIP · 최대 5MB", type=["zip"], max_upload_size=5
        )
    if not upload:
        st.session_state.pop("upload_inventory", None)
        return app_inventory(), "MARKET LENS AI"
    data = upload.getvalue()
    key = sha256(data).hexdigest()
    digest, inv = st.session_state.get("upload_inventory", (None, None))
    try:
        if digest != key:
            st.session_state.pop("upload_inventory", None)
            inv = project.scan(data)
            st.session_state["upload_inventory"] = (key, inv)
        else:
            st.caption("같은 ZIP의 이전 결과를 사용합니다. (세션 분석 캐시)")
        return inv, "업로드 프로젝트"
    except (ValueError, BadZipFile, OSError, RuntimeError, EOFError, zlib.error):
        st.warning(
            "이 파일은 읽을 수 없습니다. 암호가 없는 일반 ZIP인지, 전체 크기가 5MB 이하인지 확인하세요."
        )
        return None, "판정 생략"


def fetch_items():
    auto = st.toggle("연결 중 10분마다 자동 갱신", key="auto_brief")

    @st.fragment(run_every=feeds.INTERVAL if auto else None)
    def poll():
        manual = st.button("지금 뉴스 수집")
        if manual or auto:
            previous = {news.identity(i) for i in feeds.articles(storage.feeds())}
            with st.spinner("공개 피드 조회 중…"):
                updated = feeds.refresh(manual=manual)
            if updated:
                now = {news.identity(i) for i in feeds.articles(storage.feeds())}
                st.session_state["new_count"] = len(now - previous)
                st.rerun()
            elif manual:
                st.caption("최근 5분 안에 조회했습니다. 저장한 결과를 유지합니다.")

    poll()
    cache = storage.feeds()
    failed = sum(r["status"].startswith("실패") for r in cache.values())
    if failed:
        st.caption(f"출처 {failed}곳의 갱신에 실패했습니다. 해당 출처는 이전에 저장한 뉴스만 표시합니다.")
    with st.expander("출처별 수집 기록"):
        if not cache:
            st.caption("첫 수집 전입니다.")
        for name, row in cache.items():
            st.text(
                f"{name}  ·  {row['status']}  ·  시도 {stamp(feeds.utc(row['attempted']))}"
                f"  ·  마지막 저장 {stamp(feeds.utc(row['succeeded'])) if row['succeeded'] else '없음'}"
            )
        st.caption(
            "최근 하루 동안 GDELT가 찾은 영어 기사와 공식 개발자 공지를 조회합니다."
        )
    return cache


def evidence_details(ev, label):
    if not ev:
        st.caption("프로젝트에서 공지와 관련된 프로그램을 찾지 못했습니다.")
        return
    st.text(
        f"{label} · {ev['package']} · 설치 버전 {ev['installed'] or '미확인'} · 파일에 지정한 버전 {ev['pinned'] or '미확인'}"
    )
    if ev["requirements"]:
        st.text("설치 목록  " + " / ".join(ev["requirements"][:4]))
    if ev["imports"]:
        st.text(
            f"코드에서 불러온 곳 {len(ev['imports'])}개  ·  " + " / ".join(ev["imports"][:3])
        )
    if ev["calls"]:
        st.text(
            f"함수를 사용하는 것으로 보이는 곳 {len(ev['calls'])}개  ·  " + " / ".join(ev["calls"][:2])
        )
    result = {True: "범위 일치", False: "범위 밖", None: "판단 불가"}[ev["affected"]]
    st.caption(
        f"공지 대상 버전 {ev['spec'] or '정보 부족'} · {result} · 함수 이름이 같아도 실제 장애가 발생한다는 뜻은 아닙니다."
    )


def market_button(card, demo):
    if not card["targets"]:
        st.caption(
            "개인 영향만 표시합니다. 확인된 시장 사건 또는 연결할 관심 종목이 없습니다."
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


def insight_button(card):
    key = (
        "ai_"
        + sha256(
            str(
                (
                    card["key"],
                    card.get("summary"),
                    config.LLM_MODEL,
                    config.LLM_PROVIDER,
                )
            ).encode()
        ).hexdigest()
        + str((bool(card["tools"]), bool(card["projects"])))
    )
    st.caption(
        "선택 시 제목·제공 요약·분류와 기술 및 프로젝트 일치 여부만 설정한 모델에 전송합니다. 비용이 발생할 수 있습니다."
    )
    if st.button(
        "AI 한국어 요약과 영향 분석", key="btn" + key, disabled=key in st.session_state
    ):
        try:
            with usage.measure() as row:
                st.session_state[key] = impact.analyze(card)
        except LLMError as exc:
            st.warning(str(exc))
        except (OSError, sqlite3.Error, ValueError):
            st.warning("분석을 저장하지 못했습니다. 로컬 DB를 확인하세요.")
        finally:
            usage.finish(row)
            st.session_state.setdefault("insight_usage", []).append(row)
    if key in st.session_state:
        for field, name in [
            ("summary_ko", "한국어 요약"),
            ("opportunity", "AI 해석 · 기회"),
            ("risk", "AI 해석 · 위험"),
            ("uncertainty", "불확실성"),
            ("action", "권장 행동"),
        ]:
            st.text(name + "   " + st.session_state[key][field])


def _article_label(card, state):
    """접힌 카드도 제목과 우선순위만으로 골라 읽을 수 있게 한다."""
    title = " ".join(headline(card).split())
    # 외부 제목에 포함된 링크나 이미지가 펼침 제목의 마크다운이 되지 않게 한다.
    title = re.sub(r"([\\`*_{}\[\]<>#!|~$])", r"\\\1", title)
    flag = "읽음 · " if state == "read" else ""
    return f"{flag}{PRIORITY[card['priority']]}　·　{title}"


def show_card(card, state, demo, label, *, first=True):
    key = card["key"]
    if demo:
        when = (
            "시연용"
            if card["provider"] == "example"
            else "발표 " + stamp(card["published_at_utc"]) + " · 과거 사건"
        )
    else:
        when = "발표 " + stamp(card.get("published_at_utc"))
        when += " · 수집 " + stamp(card.get("collected_at_utc"))
        if card.get("seen_at_utc"):
            when += " · GDELT 포착 " + stamp(card["seen_at_utc"])

    title = headline(card)
    subtitle = summary(card) if title == card["title"] else ""
    related = set(card["projects"])
    if card["evidence"]:
        related.add(label)
    connections = sorted(related) + list(dict.fromkeys(card["tickers"] + card["targets"]))
    if state == "read":
        when += " · 읽음"

    # 첫 기사는 바로 읽고, 뒤의 기사들은 같은 화면에서 제목으로 골라 펼친다.
    container = (
        st.container(border=True)
        if first
        else st.expander(_article_label(card, state), key="article_" + key)
    )
    with container:
        heading = f'<div class="lead">{escape(title)}</div>' if first else ""
        if subtitle and subtitle != title:
            heading += f'<div class="desc">{escape(subtitle)}</div>'
        html(f"""<div class="line">{pill(card)}<small>{escape(card['source'])} · {escape(when)}</small></div>
        {heading}
        <div class="analysis"><b class="green">나와 어떤 관련이 있나요?</b>
        <div class="desc">{escape(card['interpretation'])}</div>
        <small>{escape(" · ".join(connections))}</small></div>
        <div class="note"><b>확인할 일</b>　{escape(card['todo'])}</div>""")
        if card["targets"]:
            market_button(card, demo)
        with st.container(horizontal=True):
            if feeds.safe_url(card.get("url")):
                st.link_button("원문 보기", card["url"])
            if state != "hidden":
                st.button(
                    "읽음 취소" if state == "read" else "읽음",
                    key="read" + key,
                    on_click=storage.mark,
                    args=(key, None if state == "read" else "read"),
                )
            st.button(
                "다시 표시" if state == "hidden" else "관심 없음",
                key="hide" + key,
                on_click=storage.mark,
                args=(key, None if state == "hidden" else "hidden"),
            )
        can_analyze = (
            not demo
            and config.LLM_PROVIDER != "mock"
            and card["priority"] in ("P0", "P1")
        )
        with st.expander("선정 이유와 원문 정보" + (" · AI 분석" if can_analyze else "")):
            html(f"""<div class="desc">{escape(" / ".join(card["why"]))}</div>
            <div class="pair"><div><small class="amber">주의할 점</small>{escape(card['risk'])}</div>
            <div><small class="green">활용할 점</small>{escape(card['opportunity'])}</div></div>""")
            if not card["targets"]:
                st.caption("금융 분석 보류 · " + card["hold"])
            for ev in card["evidences"]:
                evidence_details(ev, label)
            st.text(card["trust"] + " · " + card["title"])
            if card.get("summary") and card["summary"] != subtitle:
                st.text(card["summary"])
            if card.get("coverage"):
                st.caption(f"같은 사건 관련 보도 {len(card['coverage'])}건")
            for report in card.get("coverage", []):
                if feeds.safe_url(report.get("url")):
                    st.link_button("관련 보도 · " + report["source"], report["url"])
            if can_analyze:
                insight_button(card)


def briefing(cards, feedback, demo, label):
    choice = (
        st.pills(
            "기사 필터",
            pipeline.FILTERS,
            default="전체",
            key="filter",
            label_visibility="collapsed",
        )
        or "전체"
    )
    selected = pipeline.filtered(cards, choice, feedback)
    if not selected:
        st.info(
            "아직 수집한 뉴스가 없습니다. 위에서 ‘지금 뉴스 수집’을 눌러 보세요."
            if not demo and not cards and not storage.feeds()
            else "이 조건에 맞는 기사가 없습니다. 다른 필터나 관심사 설정을 확인해 주세요."
        )
        return

    count = len(selected)
    ordering = "중요도순"
    if count > 5:
        with st.container(horizontal=True, vertical_alignment="center"):
            if st.toggle("최신순으로 정렬"):
                selected.sort(
                    key=lambda c: c.get("published_at_utc") or c.get("seen_at_utc") or "",
                    reverse=True,
                )
                ordering = "최신순"
            pages = (count + 4) // 5
            page_key = "page" + choice
            if st.session_state.get(page_key, 1) > pages:
                st.session_state[page_key] = pages
            page = st.number_input(
                "페이지",
                min_value=1,
                max_value=pages,
                step=1,
                key=page_key,
                width=138,
                label_visibility="collapsed",
            )
            st.caption(f"/ {pages}페이지")
        selected = selected[(page - 1) * 5 : page * 5]
    note = "시연용 가상 공지와 과거 사건입니다." if demo else "기사 제목과 제공된 요약을 바탕으로 분류했습니다."
    st.caption(f"{ordering} · 총 {count}건　{note}")
    for index, card in enumerate(selected):
        show_card(card, feedback.get(card["key"]), demo, label, first=index == 0)


def _version_range(spec):
    """영향 범위의 단순 비교 연산자만 한국어로 읽어 준다."""
    words = {"<": "미만", ">": "초과", "<=": "이하", ">=": "이상", "==": "만", "!=": "제외"}
    parts = []
    for condition in (spec or "").split(","):
        match = re.fullmatch(r"([<>]=?|[!=]=)([0-9.]+)", condition)
        if not match:
            return spec or "범위 미확인"
        parts.append(f"{match[2]} {words[match[1]]}")
    return ", ".join(parts)


def evidence_panel(inv, notice, uid, *, found=None):
    if found is None:
        found = inv.match_all({"title": notice})
    if not found:
        st.info("프로젝트에서 공지와 일치하는 기술을 찾지 못했습니다. 설치 목록과 소스 파일이 포함됐는지 확인하세요.")
    for ev in found:
        version = ev["installed"] or ev["pinned"] or "버전 미확인"
        calls = len(ev["calls"])
        if ev["affected"] is False:
            badge, title = "동향", "확인한 버전은 공지 대상에서 제외됩니다."
            action = "다른 컴퓨터나 서버에서 다른 버전을 쓰는지만 확인하세요."
        elif ev["affected"] is True:
            badge = "우선 점검" if calls else "추가 확인"
            title = "확인한 버전이 공지 대상에 포함됩니다."
            action = (
                "아래 코드가 실제로 실행되는지 확인한 뒤 별도 환경에서 변경 사항을 시험하세요."
                if calls
                else "공지에 나온 기능을 실제 서비스에서 쓰는지 확인하세요."
            )
        else:
            badge, title = "추가 확인", "공지의 영향을 판단할 정보가 부족합니다."
            action = "실제로 설치된 버전과 원문에 적힌 버전 범위를 대조하세요."
        level = {"우선 점검": "P0", "추가 확인": "P1", "동향": "P2"}[badge]
        origin = "설치 버전" if ev["installed"] else "파일에 지정한 버전"
        html(f"""<div class="board">
        <div class="line"><span class="tag {level}">{badge}</span><b>{escape(ev['package'])}</b></div>
        <div class="lead">{title}</div>
        <div class="desc">{origin} <b>{escape(version)}</b>　·　공지 대상 <b>{escape(_version_range(ev['spec']))}</b></div>
        <div class="note"><b>확인할 일</b>　{action}</div></div>""")
        if calls:
            st.text(f"사용 가능성이 있는 코드 {calls}곳 · 첫 위치 {ev['calls'][0]}")
        with st.expander("코드 근거 펼치기 · " + ev["package"]):
            evidence_details(ev, "코드 확인 결과")
            if ev["snippets"]:
                st.code("\n".join(ev["snippets"][:50]), language="text", wrap_lines=True)
                st.caption("함수에 전달한 값은 숨겼습니다. 파일 이름 뒤 숫자는 줄 번호입니다.")
            else:
                st.caption("공지에 나온 기능을 직접 사용하는 코드는 찾지 못했습니다.")
        if uid:
            check_id = sha256((notice + uid + ev["package"]).encode()).hexdigest()
            with st.expander("배포 전 확인 목록 · " + ev["package"]):
                for i, task in enumerate(
                    [
                        "서비스에서 사용하는 버전과 공지 대조",
                        "해당 기능을 직접 쓰거나 다른 함수를 통해 쓰는지 확인",
                        "별도 환경에서 기존 기능이 잘 작동하는지 시험",
                    ]
                ):
                    st.checkbox(task, key=check_id + str(i))


def project_view(inv, label, cards, demo):
    if inv is None:
        return
    checked = inv.files - inv.skipped
    html(
        f'<div class="line"><span class="section">{escape(label)}</span>'
        f'<small>확인한 파일 {checked}개 · 읽지 못한 파일 {inv.skipped}개</small></div>'
    )
    if not checked:
        st.warning("읽을 수 있는 파일이 없습니다. ZIP에 Python 코드나 설치 목록이 있는지 확인하세요.")
        return
    related = {c["key"]: c for c in cards if c["evidences"]}
    labels = {
        key: ("가상 공지 · " if c["provider"] == "example" else "") + headline(c)
        for key, c in related.items()
    }
    labels["custom"] = "가상 공지 직접 입력"
    if "project_notice" in st.session_state and st.session_state["project_notice"] not in labels:
        st.session_state.pop("project_notice")
    which = st.selectbox(
        "관련 공지", list(labels), format_func=labels.get, key="project_notice"
    )
    if which == "custom":
        notice = st.text_input(
            "가상 공지 · 외부 전송 없음",
            pipeline.NOTICE if demo else "",
            placeholder="예시 · Pandas 4.0 미만 read_csv 지원 종료",
            max_chars=450,
            key="notice_demo" if demo else "notice_live",
        )
    else:
        c = related[which]
        notice = c["title"] + "\n" + (c.get("summary") or "")
    if notice.strip():
        # 기사 목록에서 이미 대조한 제목과 요약을 그대로 사용한다.
        evidence_panel(
            inv, notice, st.session_state.get("upload_inventory", (label,))[0],
            found=related[which]["evidences"] if which in related else None,
        )
    else:
        st.info("관련 공지를 선택하거나 기술 이름과 대상 버전을 입력하세요.")

    loaded = sum(bool(d.imports) for d in inv.packages.values())
    with st.expander(f"프로젝트의 기술 목록 · {len(inv.packages)}개"):
        rows = [
            {
                "패키지": name,
                "고정 버전": d.pinned or "—",
                "로컬 설치": d.installed or "미상",
                "import 위치": " · ".join(d.imports[:8]) or "—",
                "선언": " / ".join(d.declarations[:8]),
            }
            for name, d in sorted(inv.packages.items())
        ]
        st.caption(
            f"코드에서 직접 불러온 항목은 {loaded}개입니다. 설치 목록에는 다른 프로그램이 필요로 하는 항목도 포함됩니다. "
            "ZIP에서는 파일에 명시된 고정 버전만 비교합니다."
        )
        st.dataframe(rows, hide_index=True, width="stretch")


def demos():
    options = [
        "개인화 비교",
        "프로젝트 자동 분석",
        "영향 제외",
        "NVDA 금융 연계",
        "검증과 자율 복구",
        "분석 보류",
    ]
    idx = st.radio(
        "시연 순서",
        range(6),
        format_func=lambda i: f"{i + 1}  {options[i]}",
        horizontal=True,
    )
    st.caption(
        "가상 공지와 과거 규제 시나리오 · 금융 실행은 캐시 전용입니다. 저장된 개인 설정을 바꾸지 않습니다."
    )
    batch = pipeline.examples()
    if idx == 0:
        for col, title, profile in zip(
            st.columns(2),
            ["AI 개발 · Gemini", "모바일 기기 · Apple"],
            [
                storage.SAMPLE,
                storage.Profile(tickers=["AAPL", "TSLA"], tools=["iPhone"]),
            ],
        ):
            with col:
                rows = impact.rank(batch, profile)
                html(
                    f'<div class="board"><div class="section">{title}</div>'
                    + "".join(
                        f'<div class="row">{i}　{escape(c["title"])}<div class="meta">{escape(" / ".join(c["why"]))}</div></div>'
                        for i, c in enumerate(rows, 1)
                    )
                    + "</div>"
                )
        st.caption(
            "같은 기사 묶음에 프로필만 변경했습니다. 프로젝트 스캔 근거는 양쪽 모두 제외했습니다."
        )
    elif idx == 1:
        text = st.text_input(
            "가상 공지 · 현재 앱에서 검사", pipeline.NOTICE, max_chars=450
        )
        evidence_panel(app_inventory(), text, None)
    elif idx == 2:
        from src.briefing.versions import compare

        inv = app_inventory()
        ev = inv.match({"title": pipeline.NOTICE})
        st.write("가상 공지 · " + pipeline.NOTICE)
        for col, v, label in zip(
            st.columns(2),
            [ev["installed"] or ev["pinned"], "4.0.0"],
            ["현재 앱", "대조용 가상 버전"],
        ):
            with col:
                result = compare(ev["spec"], v)
                decision = {
                    True: "범위 일치 · 호출 경로 점검",
                    False: "범위 밖 · 긴급 알림 제외",
                    None: "판단 불가",
                }[result]
                html(
                    f'<div class="board"><div class="caps">{label}</div><div class="lead">pandas {escape(v)}</div>{decision}</div>'
                )
    elif idx in (3, 4):
        c = impact.assess(batch[-1], storage.SAMPLE)
        st.write(c["summary_ko"])
        st.write(
            c["interpretation"]
            if idx == 3
            else "첫 전망에 잘못된 숫자를 넣고 C1·C3 검출과 재작성 경로를 확인합니다."
        )
        if st.button(
            "NVDA 분석으로 연결" if idx == 3 else "오류 주입 후 실행", type="primary"
        ):
            inp = scenarios.to_inputs(
                scenarios.by_id(
                    "nvda_remote_access" if idx == 3 else "nvda_remote_access_inject"
                )
            )
            inp["pacing"] = idx == 4
            st.session_state["brief_input"] = inp
            st.rerun()
    else:
        article = st.text_input(
            "가상 신기술 뉴스",
            "스마트팩토리 로봇을 위한 3DGS 디지털 트윈 도구 공개",
            max_chars=350,
        )
        c = impact.assess({"title": article, "provider": "example"}, storage.SAMPLE)
        st.write(c["interpretation"], c["todo"])
        if not c["targets"]:
            st.info("금융 분석 보류 · " + c["hold"])
        else:
            st.info("사건 후보가 있지만 가상 입력은 금융 에이전트에 전달하지 않습니다.")
