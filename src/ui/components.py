"""화면·HTML 보고서 공용 조각(HTML 문자열을 돌려준다)."""
from __future__ import annotations

import html
import math
import re

import config
from src.agents.checks import CHECK_NAMES
from src.agents.common import ACTION_KO, DIR_KO, SURPRISE_KO, TYPE_KO, attrs_ko
from src.agents.facts import fmt_pct
from src.agents.state import NODE_LABELS
from src.analysis.similarity import LEVEL_DESC
from src.ui.style import PALETTES

BADGE_KO = {**DIR_KO, **ACTION_KO, **{k: v for k, v in SURPRISE_KO.items()}}
LEAN_ARROW = {"상승": "▲ 상승", "하락": "▼ 하락", "중립": "— 중립"}
ID_RE = re.compile(r"\[((?:F|S)\d+)\]")


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""))


def _isnan(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def signcls(x) -> str:
    if _isnan(x):
        return ""
    return "ml-up" if x > 0 else ("ml-down" if x < 0 else "")


def heat_style(x, palette: str = "us", scale: float = 0.10) -> str:
    if _isnan(x):
        return ""
    p = PALETTES[palette]
    a = min(abs(x) / scale, 1.0) * 0.55 + 0.05
    rgb = p["up"] if x > 0 else p["down"]
    return f"background:rgba({rgb},{a:.2f});"


def badge(value: str) -> str:
    if not value:
        return ""
    return f'<span class="b b-{esc(value)}">{esc(BADGE_KO.get(value, value))}</span>'


# ------------------------------------------------------------------ 칩
def render_refs(text: str, facts: dict, sources: dict) -> str:
    """'[F5]' → 값 + F5 칩, '[S1]' → 출처 링크 칩."""
    out, last = [], 0
    for m in ID_RE.finditer(text or ""):
        out.append(esc(text[last:m.start()]))
        rid = m.group(1)
        if rid.startswith("F") and rid in facts:
            f = facts[rid]
            out.append(f'<span class="fv">{esc(f["display"])}</span>'
                       f'<a class="chip f" href="#fact-{rid}" title="{esc(f["label"])}">{rid}</a>')
        elif rid.startswith("S") and rid in sources:
            s = sources[rid]
            out.append(f'<a class="chip s" href="{esc(s.get("url", ""))}" target="_blank" '
                       f'title="{esc(s.get("title", ""))}">{rid}</a>')
        else:
            out.append(f'<span class="chip bad" title="존재하지 않는 ID">{esc(rid)}?</span>')
        last = m.end()
    out.append(esc((text or "")[last:]))
    return "".join(out)


# ------------------------------------------------------------------ 헤더·카드
def ticker_header(ticker: str, last_close: float, chg: float, last_date: str) -> str:
    cls = signcls(chg)
    return (f'<div class="ml-card"><div class="ml-sub">{esc(config.COMPANY_NAMES.get(ticker, ticker))} · NASDAQ</div>'
            f'<div style="display:flex;align-items:baseline;gap:14px;flex-wrap:wrap">'
            f'<span class="ml-title">{esc(ticker)}</span>'
            f'<span style="font-size:22px;font-weight:700">${last_close:,.2f}</span>'
            f'<span class="{cls}" style="font-weight:700">{fmt_pct(chg)}</span>'
            f'<span class="ml-sub">종가 기준 {esc(last_date)}</span></div></div>')


def kpi_cards(fc: dict, stats: dict) -> str:
    lean = fc.get("lean", "중립")
    cls = {"상승": "ml-up", "하락": "ml-down"}.get(lean, "")
    a5 = stats["aggs"][str(config.MAIN_HORIZON)]
    return (
        '<div class="ml-kpis">'
        f'<div class="ml-kpi"><div class="k">전망 방향</div><div class="v {cls}">{esc(LEAN_ARROW.get(lean, lean))}</div>'
        f'<div class="s">코드 기저율 방향: {esc(stats.get("base_lean"))}</div></div>'
        f'<div class="ml-kpi"><div class="k">기간</div><div class="v">{config.MAIN_HORIZON}거래일</div>'
        f'<div class="s">SPY 대비 누적 초과수익률(CAR) 기준</div></div>'
        f'<div class="ml-kpi"><div class="k">신뢰도</div><div class="v">{esc(fc.get("confidence"))}</div>'
        f'<div class="s">표본 {a5["n"]}건 · 검색 L{stats.get("level", 0)}</div></div>'
        '</div>')


def base_rate_table(stats: dict, palette: str = "us") -> str:
    """Yahoo 시즈널리티 표 스타일: 행=지표, 열=CAR1/5/20."""
    ag = stats["aggs"]
    hs = config.HORIZONS
    head = "".join(f'<th class="{"main" if h == config.MAIN_HORIZON else ""}">CAR{h}</th>' for h in hs)

    def row(name, fn, main=False):
        cells = "".join(f"<td>{fn(ag[str(h)], h)}</td>" for h in hs)
        return f'<tr class="{"main" if main else ""}"><td class="l">{name}</td>{cells}</tr>'

    def updown(a, h):
        return f'<span class="ml-up">▲{a["up"]}</span> <span class="ml-down">▼{a["down"]}</span>'

    def pctcell(key, signed=True):
        def f(a, h):
            v = a.get(key)
            return f'<span class="{signcls(v) if signed else ""}">{fmt_pct(v, signed=signed, digits=2 if signed else 0)}</span>'
        return f

    def heat(key):
        def f(a, h):
            v = a.get(key)
            return f'<span style="{heat_style(v, palette)};padding:2px 6px;border-radius:4px">{fmt_pct(v)}</span>'
        return f

    def ci(a, h):
        return f'{fmt_pct(a.get("ci_lo"))} ~ {fmt_pct(a.get("ci_hi"))}'

    rows = (row("상승 / 하락", updown) + row("상승 비율", pctcell("hit", signed=False)) +
            row("평균", heat("mean"), main=True) + row("중앙값", heat("median")) + row("90% 신뢰구간", ci))
    return f'<table class="ml-t"><tr><th>지표</th>{head}</tr>{rows}</table>'


def similar_table(similar: list[dict], palette: str = "us") -> str:
    head = ("<tr><th>T0</th><th>사건</th><th>구분</th><th>유사도</th><th>CAR1</th>"
            '<th class="main">CAR5</th><th>CAR20</th><th>비고</th></tr>')
    body = []
    for r in similar:
        tags = []
        if r.get("overlap5"):
            tags.append('<span class="b b-warn" title="다른 사건과 겹침">겹침</span>')
        if not r.get("time_known"):
            tags.append('<span class="b b-gray" title="발표 시각 미상 → CAR1 신뢰도 낮음">시각미상</span>')
        title = esc(re.sub(r"^\[[^\]]+\]\s*", "", r["title"]))  # 방향은 배지로 보여주므로 접두어 제거
        link = f'<a href="{esc(r["source_url"])}" target="_blank">{title}</a>' if r.get("source_url") else title
        if r.get("ret_ticker"):
            link += f' <span class="ml-sub">({esc(r["ret_ticker"])})</span>'
        cells = "".join(
            f'<td style="{heat_style(r.get(f"car{k}"), palette)}">{fmt_pct(r.get(f"car{k}"))}</td>'
            for k in config.HORIZONS)
        body.append(f'<tr><td class="l">{esc(r["t0"])}</td><td class="l w">{link}</td><td class="l">{badge(r.get("badge"))}</td>'
                    f'<td>{(r.get("score") or 0):.2f}</td>{cells}<td class="l">{"".join(tags)}</td></tr>')
    return f'<table class="ml-t">{head}{"".join(body)}</table>' if body else '<div class="ml-sub">유사 사건 없음</div>'


def factor_list(items: list[dict], facts: dict, sources: dict) -> str:
    li = []
    for it in items or []:
        t = it.get("text", "")
        li.append(f'<div class="ml-li">• {render_refs(t, facts, sources)}{_extra_refs(it.get("refs"), t, facts, sources)}</div>')
    return "".join(li) or '<div class="ml-sub">없음</div>'


def _extra_refs(refs, text, facts, sources) -> str:
    shown = set(ID_RE.findall(text or ""))
    out = []
    for r in refs or []:
        rid = r.strip("[]").upper()
        if rid in shown:
            continue
        if rid in facts:
            out.append(f'<a class="chip f" href="#fact-{rid}" title="{esc(facts[rid]["label"])}: {esc(facts[rid]["display"])}">{rid}</a>')
        elif rid in sources:
            out.append(f'<a class="chip s" href="{esc(sources[rid].get("url", ""))}" target="_blank">{rid}</a>')
        else:
            out.append(f'<span class="chip bad">{esc(rid)}?</span>')
    return "".join(out)


def scenario_cards(scenarios: list[dict], facts: dict, sources: dict, n_sources: int) -> str:
    cards = []
    for sc in scenarios or []:
        cards.append(
            f'<div class="sc"><div class="c">만약 {render_refs(sc.get("condition", ""), facts, sources)}</div>'
            f'<div class="t">→ {render_refs(sc.get("tendency", ""), facts, sources)}'
            f'{_extra_refs(sc.get("refs"), sc.get("tendency", "") + sc.get("condition", ""), facts, sources)}</div>'
            f'<div class="f">기간 {sc.get("horizon", 5)}거래일 · 근거 {len(sc.get("refs", []))}개 · 출처 {n_sources}개</div></div>')
    return f'<div class="sc-grid">{"".join(cards)}</div>' if cards else '<div class="ml-sub">없음</div>'


def timeline(trace: list[dict], running_node: str | None = None) -> str:
    items = []
    for t in trace:
        badges = "".join(
            f'<span class="b {"b-warn" if b.startswith("C") or b in ("재작성", "오류 주입(시연)", "검색 확장", "방향 무관 포함", "미통과 표시", "LLM") else "b-acc"}" '
            f'title="{esc(CHECK_NAMES.get(b, ""))}">{esc(b)}</span> ' for b in (t.get("badges") or []))
        llm = t.get("llm") or {}
        llm_s = ""
        if llm.get("model"):
            llm_s = f' <span class="b b-gray">{"캐시" if llm.get("cached") else "LLM"} · {esc(llm.get("model"))}</span>'
        items.append(f'<div class="tl-i {esc(t.get("status", ""))}"><div class="tl-n">{esc(NODE_LABELS.get(t["node"], t["node"]))} {badges}{llm_s}</div>'
                     f'<div class="tl-m">{esc(t.get("message", ""))}</div></div>')
    if running_node:
        items.append(f'<div class="tl-i run"><div class="tl-n">{esc(NODE_LABELS.get(running_node, running_node))}</div>'
                     f'<div class="tl-m">실행 중…</div></div>')
    return f'<div class="tl">{"".join(items)}</div>'


def sources_panel(sources: dict) -> str:
    out = []
    for sid in sorted(sources, key=lambda s: int(s[1:])):
        s = sources[sid]
        out.append(f'<div class="src"><div class="d">{esc(sid)} · {esc(s.get("source", ""))} · {esc(s.get("published_at", "")[:10])}</div>'
                   f'<a href="{esc(s.get("url", ""))}" target="_blank">{esc(s.get("title", ""))}</a>'
                   f'<div class="x">{esc(s.get("summary", ""))}</div></div>')
    return "".join(out) or '<div class="ml-sub">출처 없음</div>'


def facts_table(facts: dict) -> str:
    rows = []
    for fid in sorted(facts, key=lambda s: int(s[1:])):
        f = facts[fid]
        n_ev = len(f.get("event_ids") or [])
        rows.append(f'<tr id="fact-{fid}"><td class="l"><b>{fid}</b></td><td class="l">{esc(f["label"])}</td>'
                    f'<td>{esc(f["display"])}</td><td class="l ml-sub">{esc(f.get("calc", ""))}'
                    f'{f" · 사건 {n_ev}건" if n_ev else ""}</td></tr>')
    return ('<table class="ml-t"><tr><th>ID</th><th>항목</th><th>값</th><th>계산 근거</th></tr>'
            + "".join(rows) + "</table>")


def issues_box(unresolved: list[dict]) -> str:
    if not unresolved:
        return ""
    li = "".join(f'<div class="ml-li">• <b>{esc(i["code"])} {esc(CHECK_NAMES.get(i["code"], ""))}</b> — {esc(i["detail"])}</div>'
                 for i in unresolved)
    return f'<div class="banner amber">검증 미통과 항목 (재작성 한도 도달)</div>{li}'


def query_line(q: dict) -> str:
    return (f'{esc(TYPE_KO.get(q["event_type"], q["event_type"]))} · {esc(q["ticker"])} · T0 {esc(q["t0"])} · '
            f'{esc(attrs_ko(q["event_type"], q["attrs"]))}')


def level_note(stats: dict) -> str:
    lv = stats.get("level", 0)
    return f"검색 단계 L{lv}: {LEVEL_DESC.get(lv, '')}"


def news_feed(df) -> str:
    """Finviz 뉴스 피드 스타일(날짜 그룹 · 시각 · 제목 · 매체)."""
    if df is None or len(df) == 0:
        return '<div class="ml-sub">저장된 최근 뉴스가 없습니다.</div>'
    out, cur = [], None
    for _, r in df.iterrows():
        d = (r.get("published_at_utc") or "")[:10]
        if d != cur:
            out.append(f'<div class="news-g">{esc(d)}</div>')
            cur = d
        tm = (r.get("published_at_utc") or "")[11:16]
        out.append(f'<div class="news-i"><span class="tm">{esc(tm)}</span><a href="{esc(r["url"])}" target="_blank">'
                   f'{esc(r["title"])}</a> <span class="so">({esc(r["source"])})</span></div>')
    return "".join(out)
