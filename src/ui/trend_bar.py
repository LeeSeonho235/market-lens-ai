"""브리핑의 전체 공개 피드로 만드는 한 줄 사건 탐색기."""

import time
from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st

from src.briefing import feeds, storage, trends

KST = ZoneInfo("Asia/Seoul")
CSS = """
<style>
.st-key-trend_frame [data-testid=stHorizontalBlock] {
  flex-wrap:nowrap!important; overflow-x:auto; scrollbar-width:thin;
  scrollbar-color:var(--line) transparent; white-space:nowrap;
  padding:4px 10px; border-block:1px solid var(--line);
  font-size:14px; color:var(--muted); gap:6px;
}
.st-key-trend_frame [data-testid=stHorizontalBlock]>div {
  flex:0 0 auto!important; width:max-content!important; min-width:0!important;
}
.st-key-trend_frame strong { color:var(--accent); padding-right:4px }
.st-key-trend_frame em { color:var(--warn); font-style:normal }
.st-key-trend_frame [data-testid=stHorizontalBlock]>div:last-child { margin-left:auto }
.stApp .st-key-trend_frame .stButton button {
  min-height:35px; padding:4px 10px; border-radius:7px; background:var(--panel);
  border:1px solid var(--line); white-space:nowrap; color:var(--text);
}
.stApp .st-key-trend_frame .stButton button p { font-size:14px; font-weight:550 }
.stApp .st-key-trend_frame .stButton button:is(:hover,:focus-visible,[kind=primary]) {
  color:var(--accent); border-color:var(--accent); background:#142e2c;
}
.stApp .st-key-trend_frame button[kind=primary] p { color:var(--accent) }
@media (max-width:800px) {
  .st-key-trend_frame [data-testid=stHorizontalBlock] { padding:3px 0; font-size:13px }
  .stApp .st-key-trend_frame .stButton button { min-height:40px; padding:4px 8px }
}
</style>
"""


def _render(report, demo):
    title = "예시 트렌드" if demo else "최근 1시간 뉴스"
    status = []
    if report.total < 2:
        status.append("최근 뉴스 부족")
    if not report.comparable:
        status.append("비교 준비 중")
    if not demo:
        if report.updated:
            stamp = datetime.fromtimestamp(report.updated, KST)
            status.append(f"{stamp:%m/%d %H:%M} KST 갱신")
        else:
            status.append("성공 기록 없음")
        if report.stale:
            status.append("<em>20분 이상 지연</em>")
        if report.failures:
            status.append(f"<em>출처 {report.failures}곳 실패</em>")
    st.html(CSS)
    with st.container(key="trend_frame"), st.container(horizontal=True, wrap=False, vertical_alignment="center"):
        st.html(f"<strong>{title}</strong>", width="content")
        for i, trend in enumerate(report.leaders):
            active = st.session_state.get("trend_sector") == trend.sector
            label = f"{trend.sector} {trend.count}건 {trend.label}".strip()
            if st.button(
                label,
                key=f"trend_{i}_{trend.sector}",
                type="primary" if active else "secondary",
                wrap=False,
                help="최근 한 시간의 고유 사건을 브리핑에서 보기 · GDELT는 기사 발견 시각 기준",
            ):
                st.session_state["trend_jump"] = True
                st.session_state["trend_sector"] = trend.sector
                st.session_state["trend_keys"] = set(trend.keys)
                st.session_state["next_tab"] = "테크·시장 브리핑"
                # 자동 갱신 때는 트렌드만 그린다. 사용자가 이동할 때에만 앱을 다시 그린다.
                st.rerun()
        if report.comparable:
            status.insert(0, "↑↓ 직전 1시간 대비 뉴스 건수")
        st.html(" · ".join(status), width="content")


def show(items, demo, auto=True):
    if demo:
        _render(trends.summarize(items, int(time.time()), demo=True), True)
        return

    @st.fragment(run_every=feeds.INTERVAL if auto else None)
    def live():
        if auto:
            feeds.refresh()
        now = int(time.time())
        cache = feeds.active_cache()
        polls = [(name, t) for name, t in storage.recent_polls(now) if name in cache]
        report = trends.summarize(
            feeds.articles(cache), now, cache=cache, polls=polls
        )
        _render(report, False)

    live()
