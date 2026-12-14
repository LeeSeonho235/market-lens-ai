"""Streamlit 브리핑 화면. 고정 공개 피드와 로컬 프로필의 경계를 유지한다."""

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
from src.ui.dashboard import html, metrics, pill, stamp, summary

KST = ZoneInfo("Asia/Seoul")
ET = ZoneInfo("America/New_York")
LABEL = {"P0": "즉시 확인", "P1": "영향 가능", "P2": "분야 동향"}
COLOR = {"P0": "#ffc166", "P1": "#52dfc9", "P2": "#9ebafa"}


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
            st.caption("동일 ZIP · 세션 분석 캐시 사용")
        return inv, "업로드 프로젝트"
    except (ValueError, BadZipFile, OSError, RuntimeError, EOFError, zlib.error):
        st.warning(
            "유효한 일반 ZIP이 아니거나 용량 한도를 초과했습니다. 프로젝트 판정을 생략합니다."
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
    with st.expander(
        "공급자별 수집 기록",
        expanded=bool(
            cache and any(r["status"].startswith("실패") for r in cache.values())
        ),
    ):
        if not cache:
            st.caption("첫 수집 전입니다.")
        for name, row in cache.items():
            st.text(
                f"{name}  ·  {row['status']}  ·  시도 {stamp(feeds.utc(row['attempted']))}"
                f"  ·  마지막 저장 {stamp(feeds.utc(row['succeeded'])) if row['succeeded'] else '없음'}"
            )
        st.caption(
            "공개 검색어로 최근 하루 GDELT 영어 기사와 공식 개발자 공지를 조회합니다. 장애 시 이전 캐시의 날짜를 확인하세요."
        )
    return cache


def evidence_details(ev, label):
    if not ev:
        st.caption("선택한 소스에서 적용 대상 패키지를 특정하지 못했습니다.")
        return
    st.text(
        f"{label} · {ev['package']} · 설치 {ev['installed'] or '미상'} · 고정 {ev['pinned'] or '미상'}"
    )
    if ev["requirements"]:
        st.text("의존성 선언  " + " / ".join(ev["requirements"][:4]))
    if ev["imports"]:
        st.text(
            f"직접 import {len(ev['imports'])}곳  ·  " + " / ".join(ev["imports"][:3])
        )
    if ev["calls"]:
        st.text(
            f"직접 호출 후보 {len(ev['calls'])}곳  ·  " + " / ".join(ev["calls"][:2])
        )
    result = {True: "범위 일치", False: "범위 밖", None: "판단 불가"}[ev["affected"]]
    st.caption(
        f"공지 버전 범위 {ev['spec'] or '정보 부족'} · {result} · 호출 이름 일치만으로 장애를 확정할 수 없습니다."
    )


def market_button(card, demo):
    if not card["targets"]:
        st.caption(
            "개인 영향만 표시합니다. 확인된 시장 사건 또는 연결할 관심 종목이 없습니다."
        )
        return
    key = card["key"]
    tk = st.selectbox("시장 분석 후보", card["targets"], key="tk" + key)
    if not demo:
        st.caption(
            "원문에서 실제 발표와 해당 종목의 관련성을 확인하세요. 입력한 기사는 금융 모델로 전달됩니다."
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
        "시장 분석 실행", key="go" + key, disabled=not demo and not (date and confirmed)
    ):
        if demo:
            inp = scenarios.to_inputs(scenarios.by_id(card["scenario"]))
            inp.update(ticker=tk)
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


def show_card(card, state, demo, label):
    key = card["key"]
    source = card["source"]
    when = (
        "발표 "
        + stamp(card.get("published_at_utc"))
        + " · 수집 "
        + stamp(card.get("collected_at_utc"))
    )
    if card.get("seen_at_utc"):
        when += " · GDELT 포착 " + stamp(card["seen_at_utc"])
    if demo:
        when = (
            "시연용 · 실시간 수집 없음"
            if card["provider"] == "example"
            else "발표 " + stamp(card["published_at_utc"]) + " · 저장 시나리오"
        )
    related = set(card["projects"])
    if card["evidence"]:
        related.add(label)
    with st.container(border=True):
        html(f"""<div class="line">{pill(card)}<small>{escape(source)}　·　{escape(when)}</small></div>
        <div class="lead">{escape(card["title"])}</div><div class="desc">{escape(summary(card))}</div>
        <div class="analysis"><b class="green">개인 영향　</b>{escape(card["interpretation"])}<div class="desc">{escape("　/　".join(card["why"]))}</div>
        <small>프로젝트　{escape(", ".join(sorted(related)) or "미확인")}　 ·　종목　{escape(", ".join(dict.fromkeys(card["tickers"] + card["targets"])) or "미확인")}</small></div>
        <div class="pair"><div><small class="amber">위험</small>{escape(card["risk"])}</div><div><small class="green">기회</small>{escape(card["opportunity"])}</div></div>
        <div class="note">확인할 일　{escape(card["todo"])}</div>""")
        with st.expander("원문 정보와 선정 근거"):
            st.text(card["trust"])
            if card.get("coverage"):
                st.caption(f"같은 사건 관련 보도 {len(card['coverage'])}건")
            if card.get("summary"):
                st.text(card["summary"])
            for report in card.get("coverage", []):
                if feeds.safe_url(report.get("url")):
                    st.link_button("관련 보도 · " + report["source"], report["url"])
            for ev in card["evidences"]:
                evidence_details(ev, label)
            if (
                not demo
                and config.LLM_PROVIDER != "mock"
                and card["priority"] in ("P0", "P1")
            ):
                insight_button(card)
        if card["targets"]:
            market_button(card, demo)
        else:
            st.caption("금융 분석 보류 · " + card["hold"])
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
        st.info("이 조건에 맞는 기사가 없습니다.")
        return
    st.caption(
        f"중요도순 · {len(selected)}건 · 가상 공지는 실제 변경 사항이 아닙니다."
        if demo
        else f"중요도순 · {len(selected)}건 · 한국어 개요는 제목과 제공 요약 기준입니다."
    )
    if len(selected) > 5:
        if st.toggle("최신순으로 정렬"):
            selected.sort(
                key=lambda c: c.get("published_at_utc") or c.get("seen_at_utc") or "",
                reverse=True,
            )
        page = st.number_input(
            "페이지",
            min_value=1,
            max_value=(len(selected) + 4) // 5,
            step=1,
            key="page" + choice,
        )
        selected = selected[(page - 1) * 5 : page * 5]
    for card in selected:
        show_card(card, feedback.get(card["key"]), demo, label)


def evidence_panel(inv, notice, uid):
    found = inv.match_all({"title": notice})
    if not found:
        st.info(
            "관련 선언과 import를 식별하지 못했습니다. 패키지 이름 또는 분석 범위를 확인하세요."
        )
    for ev in found:
        result = {True: "범위 일치", False: "범위 밖", None: "판단 불가"}[
            ev["affected"]
        ]
        decision = (
            "긴급 알림 제외"
            if ev["affected"] is False
            else "우선 점검"
            if ev["affected"] and ev["calls"]
            else "추가 확인"
        )
        steps = [
            ("공지 발견", ev["package"]),
            ("의존성", f"선언 {len(ev['requirements'])} · import {len(ev['imports'])}"),
            ("버전 대조", f"{ev['installed'] or ev['pinned'] or '미상'} · {result}"),
            ("코드 위치", f"직접 호출 후보 {len(ev['calls'])}곳"),
            ("영향 판단", decision),
            ("대응", "배포 환경 확인"),
        ]
        html(
            '<div class="steps">'
            + "".join(
                f'<div class="step"><span class="caps">0{i}</span><strong>{name}</strong><small>{escape(value)}</small></div>'
                for i, (name, value) in enumerate(steps, 1)
            )
            + "</div>"
        )
        with st.expander(
            "코드 근거 펼치기 · " + ev["package"], expanded=bool(ev["calls"])
        ):
            evidence_details(ev, "정적 분석")
            if ev["snippets"]:
                st.code(
                    "\n".join(ev["snippets"][:50]), language="text", wrap_lines=True
                )
            else:
                st.caption("공지의 API 이름과 일치하는 직접 호출을 찾지 못했습니다.")
            st.caption(
                "인수는 숨겼습니다. 별칭과 줄 번호는 소스에서 추출한 후보입니다. 동적 호출·간접 참조와 실행 여부는 확인이 필요합니다."
            )
        if uid:
            check_id = sha256((notice + uid + ev["package"]).encode()).hexdigest()
            for i, task in enumerate(
                [
                    "배포 패키지와 공지 적용 범위 대조",
                    "호출 경로 및 래퍼 사용 여부 점검",
                    "별도 환경에서 호환성 시험 후 전환 여부 결정",
                ]
            ):
                st.checkbox(task, key=check_id + str(i))


def project_view(inv, label, cards, demo):
    if inv is None:
        return
    metrics(
        [
            ("분석 파일", inv.files - inv.skipped),
            ("라이브러리 후보", len(inv.packages)),
            ("직접 import", sum(bool(d.imports) for d in inv.packages.values())),
            ("파싱 생략", inv.skipped),
        ]
    )
    with st.expander(label + " · 선언 및 직접 import 목록"):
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
        st.dataframe(rows, hide_index=True, width="stretch")
        st.caption(
            "ZIP은 고정 버전만 비교합니다. 선언에는 간접 의존성이, import에는 로컬 모듈이 포함될 수 있습니다."
        )
    related = [c for c in cards if c["evidences"]]
    labels = [
        ("가상 공지 · " if c["provider"] == "example" else "") + c["title"]
        for c in related
    ] + ["가상 공지 직접 입력"]
    which = st.selectbox(
        "관련 공지", range(len(labels)), format_func=lambda i: labels[i]
    )
    if which == len(related):
        notice = st.text_input(
            "가상 공지 · 외부 전송 없음", pipeline.NOTICE, max_chars=450
        )
    else:
        c = related[which]
        notice = c["title"] + "\n" + (c.get("summary") or "")
        st.caption(
            ("가상 공지 · " if c["provider"] == "example" else "수집 공지 · ")
            + c["todo"]
        )
    evidence_panel(inv, notice, st.session_state.get("upload_inventory", (label,))[0])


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
