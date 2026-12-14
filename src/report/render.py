"""다운로드용 HTML 보고서(밝은 테마, 인쇄 가능, 11개 섹션 고정 순서)."""
from __future__ import annotations

from datetime import datetime

from jinja2 import Template

import config
from src.report import charts
from src.ui import components as C
from src.ui.style import css

TEMPLATE = Template("""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>MARKET LENS AI 보고서 — {{ q.ticker }} {{ q.t0 }}</title>
{{ style }}
<style>
body { background:var(--bg); color:var(--text); font-family: -apple-system, "Apple SD Gothic Neo", "Malgun Gothic", "Noto Sans KR", sans-serif;
  max-width: 1040px; margin: 0 auto; padding: 28px 22px 60px; }
h1 { font-size: 24px; margin: 0 0 4px; } h2 { font-size: 17px; margin: 26px 0 10px; padding-top: 6px; border-top: 1px solid var(--line); }
.grid2 { display:grid; grid-template-columns: 1fr 1fr; gap: 12px; }
table.ml-t {display:block;overflow-x:auto}
@media(max-width:750px){.grid2,.ml-kpis{grid-template-columns:minmax(0,1fr)} body{padding:16px;overflow-wrap:anywhere} }
@media print { .nav { display:none; } h2 { break-after: avoid; } }
</style></head><body>
<div class="ml-sub">MARKET LENS AI · 생성 {{ generated }} · 데이터 기준일 {{ data_date }}{% if synthetic %} · <b style="color:#dc2626">합성 데이터(실제 시장 아님)</b>{% endif %}</div>
{% if mock %}<div class="banner amber">모의 LLM 시연 · 실제 모델 응답이 아닙니다.</div>{% endif %}
<h1>{{ query_line }}</h1>
<div class="ml-sub">CAR은 종목과 SPY의 일별 수익률 차이 합입니다. 주가 자체의 변동률과 구분하세요.</div>
<div class="nav">{% for a, t in nav %}<a href="#{{ a }}">{{ t }}</a>{% endfor %}</div>

<h2 id="s1">1. 한 줄 요약</h2>
<div class="ml-card"><b>{{ headline }}</b><div class="ml-li">{{ summary }}</div></div>
{{ kpis }}

<h2 id="s2">2. 무슨 일이 있었나</h2>
<div class="ml-li">{{ news_summary }}</div>
{% for kp in key_points %}<div class="ml-li">• {{ kp }}</div>{% endfor %}

<h2 id="s3">3. 과거 유사 사건</h2>
<div class="ml-sub">{{ level_note }}</div>
{{ similar_table }}
<div>{{ path_chart }}</div>

<h2 id="s4">4. 기저율</h2>
<div class="grid2"><div>{{ base_table }}</div><div>{{ bars_chart }}</div></div>

<h2 id="s5">5. 상승 요인 / 하락 요인</h2>
<div class="grid2"><div class="ml-card"><div class="ml-h">상승 요인</div>{{ bull }}</div>
<div class="ml-card"><div class="ml-h">하락 요인</div>{{ bear }}</div></div>
<div class="ml-li"><b>기저율:</b> {{ base_rate }}</div>
<div class="ml-li"><b>방향 판단 근거:</b> {{ lean_reason }}</div>

<h2 id="s6">6. 조건부 시나리오</h2>
{{ scenarios }}

<h2 id="s7">7. 반대 근거 (악마의 변호인)</h2>
<div class="grid2"><div class="ml-card"><div class="ml-h">반대 논거</div>{{ counter }}</div>
<div class="ml-card"><div class="ml-h">과거와 지금의 환경 차이</div>{{ regime }}</div></div>
{% if cex %}<div class="ml-sub">반례(평균과 반대로 움직인 사례): {{ cex }}</div>{% endif %}

<h2 id="s8">8. 불확실성과 한계</h2>
{{ issues }}
{% for l in limits %}<div class="ml-li">• {{ l }}</div>{% endfor %}
{% if actual %}<div class="ml-card"><div class="ml-h">사후 확인 — 이번 사건의 실제 반응(전망 에이전트에는 보여주지 않은 값)</div>{{ actual }}</div>{% endif %}

<h2 id="s9">9. 계산 근거</h2>
{{ facts_table }}

<h2 id="s10">10. 출처</h2>
{{ sources }}

<h2 id="s11">11. 면책</h2>
<div class="ml-disc">{{ disclaimer }}</div>
</body></html>""")

NAV = [("s1", "요약"), ("s2", "사건"), ("s3", "유사 사건"), ("s4", "기저율"), ("s5", "요인"), ("s6", "시나리오"),
       ("s7", "반대 근거"), ("s8", "한계"), ("s9", "계산 근거"), ("s10", "출처")]


def limitations(state: dict) -> list[str]:
    st = state["stats"]
    q = state["query_event"]
    out = [f"표본 {st['aggs'][str(config.MAIN_HORIZON)]['n']}건 — 과거 패턴이 반복된다는 보장은 없습니다.",
           C.level_note(st)]
    if st.get("time_unknown_share", 0) > 0.3:
        out.append("발표 시각을 모르는 사건 비중이 높아 CAR1(당일 반응)은 참고만 하고 CAR5를 기준으로 봅니다.")
    if st.get("overlap_share", 0) > config.OVERLAP_ALERT:
        out.append("다른 사건(실적·FOMC 등)과 겹친 사례가 많아 반응을 이 사건 하나로 설명하기 어렵습니다.")
    if q["event_type"] == "fomc":
        out.append("FOMC는 시장 전체가 움직이는 사건이라 SPY 대비 초과수익률에는 종목의 시장 민감도(베타)가 섞입니다. "
                   "SPY 원수익률을 함께 보세요.")
    if q["event_type"] == "export_control":
        out.append("수출 규제 과거 사례는 수가 적고, 공식 자료와 2차 보도가 섞여 있습니다.")
    out.append("가격은 수정종가 일봉 기준이며 거래비용·장중 변동은 반영하지 않습니다.")
    return out


def actual_html(actual: dict) -> str:
    if not actual:
        return ""
    cells = " · ".join(f"CAR{k} {C.fmt_pct(actual.get(f'car{k}'))}" for k in config.HORIZONS)
    return f'<div class="ml-li">{cells} <span class="ml-sub">(가격 데이터 {C.esc(actual.get("available_through", ""))}까지)</span></div>'


def render(state: dict, palette: str = "us") -> str:
    facts, sources = state["facts"], state.get("sources") or {}
    fc, st, q = state["forecast"], state["stats"], state["query_event"]
    na = state.get("news_analysis") or {}
    cc = (state.get("critique") or {}).get("counter_case") or {}
    rep = state.get("report") or {}
    path_fig = charts.car_path(state.get("similar") or [], state.get("actual_outcome"), light=True, palette=palette)
    bar_fig = charts.mean_bars(st, light=True, palette=palette)
    try:
        from src.analysis.datastore import get_store
        data_date = get_store().cal.last().strftime("%Y-%m-%d")
    except Exception:
        data_date = ""
    return TEMPLATE.render(
        style=css(palette, light=True), mock=config.LLM_PROVIDER=="mock", q=q, query_line=C.query_line(q), nav=NAV,
        generated=datetime.now().strftime("%Y-%m-%d %H:%M"), data_date=data_date, synthetic=config.IS_SYNTHETIC,
        headline=C.render_refs(rep.get("headline", ""), facts, sources),
        summary=C.render_refs(rep.get("summary", ""), facts, sources),
        kpis=C.kpi_cards(fc, st), news_summary=C.esc(na.get("summary_ko", "")),
        key_points=[C.esc(k) for k in na.get("key_points", [])],
        level_note=C.esc(C.level_note(st)), similar_table=C.similar_table(state.get("similar") or [], palette),
        path_chart=path_fig.to_html(full_html=False, include_plotlyjs="inline"),
        bars_chart=bar_fig.to_html(full_html=False, include_plotlyjs=False),
        base_table=C.base_rate_table(st, palette),
        bull=C.factor_list(fc.get("bull_factors"), facts, sources),
        bear=C.factor_list(fc.get("bear_factors"), facts, sources),
        base_rate=C.render_refs(fc.get("base_rate_text", ""), facts, sources),
        lean_reason=C.render_refs((fc.get("lean_reason") or {}).get("text", ""), facts, sources),
        scenarios=C.scenario_cards(fc.get("scenarios"), facts, sources, len(sources)),
        counter=C.factor_list(cc.get("arguments"), facts, sources),
        regime=C.factor_list(cc.get("regime_differences"), facts, sources),
        cex=", ".join(f"{c['t0']} {c['label']}" for c in state.get("counterexamples") or []),
        issues=C.issues_box(state.get("unresolved") or []),
        limits=[C.esc(x) for x in limitations(state)], actual=actual_html(state.get("actual_outcome") or {}),
        facts_table=C.facts_table(facts), sources=C.sources_panel(sources), disclaimer=config.DISCLAIMER,
    )
