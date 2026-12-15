"""Monthly announcement calendar, displayed in KST without loading external assets."""

import calendar
import json
from collections import defaultdict
from datetime import datetime
from html import escape

import streamlit as st

import config
from src.alerts.stock_report import impact_lines
from src.economic_calendar import KST, load_events

_STYLE = """
<style>
.mlc{--rim:#303b48;--fg:#edf3f7;--sub:#b0bece;--aqua:#5debce;color:var(--fg);font-variant-numeric:tabular-nums}
.mlc *{box-sizing:border-box}
.mlc .calwrap{display:grid;grid-template-columns:minmax(0,1.75fr) minmax(318px,1fr);gap:20px;align-items:start}
.mlc .calpanel{border:1px solid var(--rim);background:#121922;border-radius:15px;overflow:hidden}
.mlc .calbar{padding:17px 19px;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
.mlc .calbar strong{font-size:18px;color:var(--fg);font-weight:750}
.mlc .calbar span,.mlc .legend{font-size:13px;color:var(--sub)}
.mlc .month{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));background:var(--rim);gap:1px}
.mlc .weekday{background:#202b37;text-align:center;color:var(--sub);font-size:13px;padding:7px}
.mlc .day{font-family:inherit;min-width:0;min-height:90px;background:#141d27;border:0;border-radius:0;color:var(--fg);padding:7px;text-align:left;display:flex;flex-direction:column;gap:4px;position:relative;align-items:stretch}
.mlc .muted{background:#101721;color:#61758b}
.mlc button.day{cursor:pointer;background:#192631}
.mlc button.day:is(:hover,:focus-visible,[aria-pressed=true]){outline:2px solid var(--aqua);outline-offset:-2px;background:#1b3439}
.mlc .number{font-size:14px;font-weight:600;display:flex;justify-content:space-between;align-items:center}
.mlc .now{color:#092326;background:var(--aqua);border-radius:5px;padding:0 5px}
.mlc .event{display:flex;justify-content:space-between;align-items:center;gap:3px;box-sizing:border-box;border-left:2px solid currentColor;border-radius:3px;padding:4px;font-size:12px;font-weight:700;line-height:1.25}
.mlc .s90{color:#ffabb2;background:#432831}
.mlc .s80{color:#ffd28b;background:#3e3324}
.mlc .s60{color:#9ad5ff;background:#203449}
.mlc .legend{border-top:1px solid var(--rim);display:flex;gap:9px 19px;flex-wrap:wrap;padding:13px 17px}
.mlc .legend span:before{content:'●';color:var(--dot);margin-right:6px;font-size:11px}
.mlc .agenda{max-height:555px;overflow-y:auto;scrollbar-width:thin}
.mlc .record{border-top:1px solid var(--rim);padding:16px 18px;line-height:1.52}
.mlc .date{font-size:13px;color:var(--aqua);display:flex;align-items:center;justify-content:space-between;gap:6px}
.mlc .rating{font-size:13px;font-weight:700;border-radius:5px;padding:2px 9px}
.mlc .what{margin:7px 0 4px;font-size:17px;font-weight:700;letter-spacing:-.35px}
.mlc .note{font-size:13px;color:var(--sub);word-break:keep-all}
.mlc .why{font-size:14px;margin:7px 0;line-height:1.6;word-break:keep-all}
.mlc a.source,.mlc button.reset{font-family:inherit;text-decoration:none;font-size:13px;color:var(--aqua);cursor:pointer;border:0;background:transparent;padding:2px}
.mlc button.reset:disabled{color:#98a9bc;cursor:default}
.mlc a.source:hover{text-decoration:underline}
.mlc [hidden]{display:none!important}
@media(max-width:990px){.mlc .calwrap{grid-template-columns:minmax(0,1fr);gap:13px}.mlc .agenda{max-height:410px}.mlc .day{min-height:76px}}
@media(max-width:620px){.mlc .day{padding:5px 3px;min-height:64px;gap:3px}.mlc .number{font-size:12px}.mlc .event{font-size:11px;padding:3px 1px;justify-content:center}.mlc .event span{display:none}.mlc .legend{padding:10px;gap:7px;font-size:11px}.mlc .calbar{padding:12px}.mlc .calbar strong{font-size:16px}.mlc .calbar span{font-size:12px}}
</style>"""

# No external inputs, inline data or requests in the program. Numeric day keys only.
_SCRIPT = """
<script>
(() => {
 document.querySelectorAll('.mlc').forEach(root => {
  const bar=root.querySelector('.focus-title'), all=root.querySelector('.reset');
  if(!bar || !all) return;
  const choose=day=>{
    root.querySelectorAll('button.day').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.day===day)));
    root.querySelectorAll('.record').forEach(r=>r.hidden=Boolean(day && r.dataset.day!==day));
    bar.textContent=day ? Number(day)+'일 발표' : '월간 일정';
    all.disabled=!day;
    root.querySelector('.agenda').scrollTop=0;
  };
  all.onclick=()=>choose('');
  root.querySelectorAll('button.day').forEach(b=>{
    b.onclick=()=>choose(b.getAttribute('aria-pressed')==='true' ? '' : b.dataset.day);
  });
 });
})();
</script>"""


def _tone(score):
    return "s90" if score >= 90 else "s80" if score >= 80 else "s60"


def _short(item):
    return {
        "fomc": "FOMC",
        "minutes": "의사록",
        "cpi": "CPI",
        "jobs": "고용",
        "ppi": "PPI",
        "trade": "수출입",
        "jolts": "JOLTS",
        "gdp": "GDP",
        "pce": "PCE",
    }.get(item.key.split("-")[0], item.category)


def month_html(month, items, today):
    year, number = month
    grouped = defaultdict(list)
    for item in items:
        if (item.day.year, item.day.month) == month:
            grouped[item.day].append(item)
    rows = [event for day in sorted(grouped) for event in grouped[day]]
    high = sum(e.score >= 80 for e in rows)
    cells = [f'<div class="weekday">{w}</div>' for w in "월화수목금토일"]
    for d in calendar.Calendar().itermonthdates(year, number):
        matches = grouped.get(d, [])
        base = "day" if d.month == number else "day muted"
        current = 'class="now" aria-current="date"' if d == today else ""
        value = f'<div class="number"><span {current}>{d.day}</span></div>'
        if not matches:
            cells.append(f'<div class="{base}">{value}</div>')
            continue
        label = " / ".join(f"{e.title} {e.score}점 {e.time_label}" for e in matches)
        tags = "".join(
            f'<div class="event {_tone(e.score)}"><span>{escape(_short(e))}</span><b>{e.score}</b></div>'
            for e in matches
        )
        cells.append(
            f'<button type="button" class="day" data-day="{d.day}" aria-pressed="false" '
            f'aria-label="{d.month}월 {d.day}일 {escape(label)}" title="{escape(label)}">{value}{tags}</button>'
        )
    records = []
    for e in rows:
        records.append(f"""
        <div class="record" data-day="{e.day.day}">
          <div class="date"><span>{e.day:%m.%d} ({"월화수목금토일"[e.day.weekday()]})　{escape(e.time_label)}</span>
          <span class="rating {_tone(e.score)}">중요도 {e.score}점</span></div>
          <div class="what">{escape(e.title)}</div>
          <div class="note">{escape(e.note)}</div>
          <div class="why">{escape(e.reason)}</div>
          <a class="source" href="{escape(e.url, quote=True)}" target="_blank" rel="noopener noreferrer">{escape(e.source)} 공식 자료 ↗</a>
        </div>""")
    empty = '<div class="record">필터에 맞는 일정이 없습니다.</div>'
    return (
        _STYLE
        + f"""
    <section class="mlc"><div class="calwrap">
      <div class="calpanel">
        <div class="calbar"><strong>{year}년 {number}월</strong><span>발표 {len(rows)}건　·　80점 이상 {high}건</span></div>
        <div class="month">{"".join(cells)}</div>
        <div class="legend"><span style="--dot:#ffabb2">90점 이상</span><span style="--dot:#ffd28b">80~89점</span>
        <span style="--dot:#9ad5ff">79점 이하</span>한국 시간 기준</div>
      </div>
      <div class="calpanel">
        <div class="calbar"><strong class="focus-title" aria-live="polite">월간 일정</strong>
        <button type="button" class="reset" disabled>전체 보기</button></div>
        <div class="agenda">{"".join(records) or empty}</div>
      </div>
    </div></section>"""
        + _SCRIPT
    )


def _profile_tools(profile):
    with st.expander("내 종목 리포트 미리보기 · 텔레그램 설정 만들기"):
        st.caption(
            "보유 종목은 이 세션에서만 선택합니다. 관심 종목의 초기값은 웹 프로필을 따릅니다."
        )
        left, right = st.columns(2)
        held = left.multiselect("보유 종목", config.TICKERS, key="ml_hold")
        watched = right.multiselect(
            "리포트 관심 종목",
            config.TICKERS,
            default=[s for s in profile.tickers if s in config.TICKERS],
            key="ml_watch",
        )
        watched = [s for s in watched if s not in held]
        private = st.checkbox("개인 대화 형식 미리보기", key="ml_private")
        items = {
            "연준 금리 결정": ("금리", "Federal Reserve issues FOMC statement"),
            "금리 인하 가정": ("금리", "Federal Reserve issues FOMC statement"),
            "금리 인상 가정": ("금리", "Federal Reserve issues FOMC statement"),
            "엔비디아 실적": ("실적", "NVIDIA reports quarterly results"),
            "반도체 수출 규제": ("반도체 수출 규제", "Semiconductor export controls"),
        }
        choice = st.selectbox("예시 뉴스", list(items), key="ml_example")
        kind, title = items[choice]
        demo = {"kind": kind, "title": title}
        direction = {"금리 인하 가정": "lower", "금리 인상 가정": "raise"}.get(choice)
        if direction:
            demo.update(
                provider="fed",
                summary=f"The Committee decided to {direction} the target range for the federal funds rate.",
            )
        lines = impact_lines(
            demo,
            tuple(held),
            tuple(watched),
            private=private,
            limit=5,
        )
        with st.container(border=True):
            st.markdown(f"**예시 · {choice}**")
            st.caption(
                "가상 기사로 보는 종목별 분석 예시입니다. 이 화면에서는 전송하지 않습니다."
            )
            for line in lines:
                st.write(line)
            if not lines:
                st.write("선택한 종목과 이 기사 사이의 관련 근거가 부족합니다.")
        morning = st.checkbox("매일 오전 8시 리포트 포함", value=True, key="ml_morning")
        st.caption(
            "단체방에는 종목명만 표시하고 보유 여부는 숨깁니다. 종목 목록 자체는 참여자에게 보일 수 있습니다."
        )
        if st.toggle("GitHub용 설정값 표시", key="ml_show_json"):
            st.code(
                json.dumps(
                    {"holdings": held, "tickers": watched, "morning": morning},
                    ensure_ascii=False,
                    indent=2,
                ),
                language="json",
            )
            st.caption(
                "위 세 항목을 기존 NEWS_SETTINGS에 병합해 GitHub Actions 비밀값으로 저장하세요. 여기서 바꾼 값은 운영 알림에 자동 반영되지 않습니다."
            )


def show(profile, *, offline):
    now = datetime.now(KST)
    st.subheader("미국 경제 캘린더")
    st.caption(
        "발표가 있는 날짜를 누르면 일정과 중요도 근거를 볼 수 있습니다. 점수는 100점 만점의 편집 기준이며 주가 변동 확률을 뜻하지 않습니다."
    )
    items, status = (
        None if offline else st.session_state.get("ml_calendar")
    ) or load_events()
    months = sorted(
        {(e.day.year, e.day.month) for e in items} | {(now.year, now.month)}
    )
    month_field, filter_field, category_field, refresh_field = st.columns(
        [1.15, 1.15, 1.75, 1], vertical_alignment="bottom"
    )
    month = month_field.selectbox(
        "표시 월",
        months,
        index=months.index((now.year, now.month)),
        format_func=lambda m: f"{m[0]}년 {m[1]}월",
        key="ml_month",
    )
    threshold = filter_field.selectbox(
        "최소 중요도",
        [0, 70, 80, 90],
        format_func=lambda t: f"{t}점 이상" if t else "전체",
        key="ml_score",
    )
    categories = category_field.multiselect(
        "분야",
        ["통화정책", "물가", "고용", "성장"],
        placeholder="전체 분야",
        key="ml_categories",
    )
    if refresh_field.button(
        "BLS 갱신", disabled=offline, width="stretch", key="ml_bls"
    ):
        with st.spinner("미국 노동통계국 일정을 확인합니다."):
            items, status = load_events(refresh=True)
        st.session_state["ml_calendar"] = items, status
    filtered = [
        e
        for e in items
        if e.score >= threshold and (not categories or e.category in categories)
    ]
    st.html(month_html(month, filtered, now.date()), unsafe_allow_javascript=True)
    st.caption(
        status
        + " · 2026~2027년 주요 일정 선별 수록 · 예상 시각은 변경될 수 있습니다."
        + (" 데모 모드에서는 온라인 갱신이 꺼져 있습니다." if offline else "")
    )
    _profile_tools(profile)
