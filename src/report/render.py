"""인터넷 없이 열고 인쇄할 수 있는 금융 분석 보고서."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from jinja2 import Template

import config
from src.agents.common import TYPE_KO
from src.report import charts
from src.ui import components as C

# 일반 텍스트는 자동으로 이스케이프한다. 직접 생성한 HTML 조각만 safe로 표시한다.
TEMPLATE = Template(
    """<!DOCTYPE html>
<html lang="ko"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MARKET LENS AI 보고서 — {{ q.ticker }} {{ q.t0 }}</title>
<style>{{ style | safe }}</style>
</head>
<body class="{{ palette }}">
<header id="top">
  <div class="masthead">
    <div class="brand"><span aria-hidden="true"></span>MARKET LENS AI</div>
    <div class="meta">작성 {{ generated }} KST{% if data_date %} · 가격 자료 {{ data_date }}까지{% endif %}</div>
  </div>
  {% if synthetic or mock %}
  <div class="notice">
    {% if mock %}<strong>모의 LLM 시연</strong> · 분석 문장은 시연용 예시입니다.{% endif %}
    {% if synthetic %}<strong>합성 데이터</strong> · 연습용으로 만든 가격과 사건을 사용했습니다.{% endif %}
  </div>
  {% endif %}
  <h1><span>{{ q.ticker }}</span> {{ event_name }}</h1>
  <p class="event">{{ event_detail }}{% if q.announced_date and q.announced_date != q.t0 %} · 발표일 {{ q.announced_date }}{% endif %} · 기준일 {{ q.t0 }}</p>
</header>
<main>
  <section aria-labelledby="s1" class="overview">
    <h2 id="s1">1. 한 줄 요약</h2>
    <div class="lead">{{ headline | safe }}</div>
    <p>{{ summary | safe }}</p>
    {{ kpis | safe }}
    <p class="reading">여기서 상승은 종목이 시장(SPY)보다 좋은 성과를 냈다는 뜻입니다. 주가가 내려도 시장보다 덜 떨어지면 상승으로 봅니다.</p>
    <details class="terms">
      <summary>용어 쉽게 보기</summary>
      <dl>
        <dt>기준일(T0)</dt><dd>사건에 대한 시장 반응을 처음 계산하는 거래일입니다. 장 마감 후 발표했다면 다음 거래일부터 셉니다.</dd>
        <dt>SPY</dt><dd>미국 S&amp;P 500 지수를 따라가는 펀드로, 이 보고서에서 시장을 대표합니다.</dd>
        <dt>CAR5</dt><dd>종목 수익률에서 SPY 수익률을 매일 빼고 그 차이를 5거래일 동안 더한 값입니다. CAR1과 CAR20은 각각 1거래일과 20거래일 기준입니다.</dd>
        <dt>기저율</dt><dd>비슷한 과거 사건에서 관찰한 평균과 비율입니다.</dd>
        <dt>신뢰도</dt><dd>사례 수와 결과의 일관성을 보고 매긴 등급입니다. 예측이 맞을 확률을 뜻하지 않습니다.</dd>
        <dt>90% 신뢰구간</dt><dd>과거 사례로 구한 평균의 불확실성을 보여 줍니다. 구간이 넓을수록 평균을 정밀하게 추정하기 어렵습니다.</dd>
        <dt>F와 S</dt><dd>숫자 옆 F를 누르면 계산 근거로 이동합니다. S는 기사 번호이며 원문 주소가 있을 때 열 수 있습니다.</dd>
      </dl>
    </details>
  </section>
  <nav aria-label="보고서 바로가기">
    <a href="#s2">사건</a><a href="#s3">과거 사례</a><a href="#s5">전망 근거</a>
    <a href="#s7">반대 근거</a><a href="#s9">계산 근거</a><a href="#s10">출처</a>
  </nav>
  <section aria-labelledby="s2">
    <h2 id="s2">2. 무슨 일이 있었나요?</h2>
    <p>{{ news_summary }}</p>
    {% if key_points %}<ul>{% for kp in key_points %}<li>{{ kp }}</li>{% endfor %}</ul>{% endif %}
  </section>
  <section aria-labelledby="s3">
    <h2 id="s3">3. 비슷한 사건 전후, 시장과 비교하면?</h2>
    <p class="meta">가로축은 기준일(T0) 전후 거래일 수입니다. 기준일 전날의 종가를 기준으로 비교하며, 회색 선은 각각의 과거 사례입니다.</p>
    <div class="chart">{{ path_chart | safe }}</div>
    <details class="cases">
      <summary>과거 사례 {{ similar_count }}건과 출처 보기</summary>
      <p class="meta">{{ level_note }} · 겹침은 같은 시기에 다른 사건도 있었다는 뜻입니다.</p>
      <div class="scroll" tabindex="0" role="region" aria-label="과거 사례 상세 표">{{ similar_table | safe }}</div>
    </details>
  </section>
  <section aria-labelledby="s4">
    <h2 id="s4">4. 기간별로 살펴본 과거 결과</h2>
    <p>{{ base_rate | safe }}</p>
    {% if market_return %}<p>같은 사례에서 시장(SPY) 자체의 5거래일 수익률은 평균 {{ market_return | safe }}입니다.</p>{% endif %}
    <div class="comparison">
      <div class="scroll" tabindex="0" role="region" aria-label="기간별 성과 표">{{ base_table | safe }}</div>
      <div class="chart">{{ bars_chart | safe }}</div>
    </div>
    <p class="meta">시장 초과 비율은 CAR이 0보다 컸던 사례의 비율입니다. N/A는 계산에 필요한 자료가 부족한 경우입니다.</p>
  </section>
  <section aria-labelledby="s5">
    <h2 id="s5">5. 어떤 요인이 전망을 바꿀까요?</h2>
    <div class="pair">
      <div><h3 class="ml-up">상승 요인</h3>{{ bull | safe }}</div>
      <div><h3 class="ml-down">하락 요인</h3>{{ bear | safe }}</div>
    </div>
    <p><strong>판단 근거</strong> · {{ lean_reason | safe }}</p>
  </section>
  <section aria-labelledby="s6">
    <h2 id="s6">6. 조건에 따라 달라지는 전망</h2>
    {{ scenarios | safe }}
  </section>
  <section aria-labelledby="s7">
    <h2 id="s7">7. 반대 근거</h2>
    <div class="pair">
      <div><h3>전망이 빗나갈 수 있는 이유</h3>{{ counter | safe }}</div>
      <div><h3>과거와 지금의 차이</h3>{{ regime | safe }}</div>
    </div>
    {% if cex %}<p class="meta">평균과 반대로 움직인 사례 · {{ cex }}</p>{% endif %}
  </section>
  <section aria-labelledby="s8">
    <h2 id="s8">8. 해석할 때 주의할 점</h2>
    {{ issues | safe }}
    <ul>{% for item in limits %}<li>{{ item }}</li>{% endfor %}</ul>
    {% if actual %}
    <div class="actual">
      <h3>사후 확인 · 이번 사건의 실제 결과</h3>
      <p class="meta">아래 결과는 전망을 작성할 때 사용하지 않았습니다.</p>
      {{ actual | safe }}
    </div>
    {% endif %}
  </section>
  <section aria-labelledby="s9">
    <h2 id="s9">9. 계산 근거</h2>
    <div class="scroll" tabindex="0" role="region" aria-label="근거별 수치와 계산 방법">{{ facts_table | safe }}</div>
  </section>
  <section aria-labelledby="s10">
    <h2 id="s10">10. 출처</h2>
    {{ sources | safe }}
  </section>
</main>
<footer>
  <h2 id="s11">11. 면책</h2>
  <p>{{ disclaimer }}</p>
  <a href="#top">맨 위로 ↑</a>
</footer>
<script>
// 화면 너비로 만든 차트 때문에 인쇄 시 문서 전체가 작아지는 것을 방지한다.
function resizeCharts(layout) {
  for (const plot of document.querySelectorAll(".js-plotly-plot")) {
    Plotly.relayout(plot, layout);
  }
}
window.addEventListener("beforeprint", () => resizeCharts({width: 670}));
window.addEventListener("afterprint", () => resizeCharts({width: null, autosize: true}));
</script>
</body></html>""",
    autoescape=True,
)


def limitations(state: dict) -> list[str]:
    stats, q = state["stats"], state["query_event"]
    n = stats['aggs'][str(config.MAIN_HORIZON)]['n']
    out = [f"과거 사례 {n}건을 비교했습니다. 이번 결과는 달라질 수 있습니다.", C.level_note(stats)]
    if stats.get("time_unknown_share", 0) > 0.3:
        out.append("발표 시각을 모르는 사례가 많아 첫날보다 5거래일 동안의 반응을 기준으로 봅니다.")
    if stats.get("overlap_share", 0) > config.OVERLAP_ALERT:
        out.append("같은 시기에 실적 발표나 금리 결정 등이 겹쳐 이 사건 하나의 영향만 분리하기 어렵습니다.")
    if q["event_type"] == "fomc":
        out.append("금리 결정은 시장 전체에 영향을 줍니다. 종목이 시장 변화에 얼마나 민감한지에 따라 결과가 달라질 수 있습니다.")
    if q["event_type"] == "export_control":
        out.append("수출 규제는 과거 사례가 적고, 공식 자료와 언론 보도 등을 함께 사용합니다.")
    out.append("거래일별 수정종가로 계산했습니다. 거래비용과 하루 중 가격 변화는 반영하지 않았습니다.")
    return out


def actual_html(actual: dict) -> str:
    if not actual:
        return ""
    cells = " · ".join(f"CAR{k} {C.fmt_pct(actual.get(f'car{k}'))}" for k in config.HORIZONS)
    return f'<div class="ml-li">{cells} <span class="ml-sub">(가격 자료 {C.esc(actual.get("available_through", ""))}까지)</span></div>'


def _chart_html(fig, *, include_library: bool) -> str:
    """제목은 본문에서 제공한다. 작은 화면에서도 범례가 축과 겹치지 않게 한다."""
    fig.update_layout(
        title_text="",
        height=360 if include_library else 290,
        font=dict(size=13, color="#314457"),
        margin=dict(l=46, r=18, t=28, b=65),
        legend=dict(y=-0.32, font=dict(size=12)),
    )
    if include_library:
        fig.update_xaxes(title_text=None)
        fig.update_traces(line_color="#08756e", selector=dict(mode="lines", line_width=3))
        fig.update_traces(line_color="#ae6107", selector=dict(mode="lines+markers"))
    return fig.to_html(
        full_html=False,
        include_plotlyjs="inline" if include_library else False,
        config={"responsive": True, "displayModeBar": False},
    )


def render(state: dict, palette: str = "us") -> str:
    facts, sources = state["facts"], state.get("sources") or {}
    fc, st, q = state["forecast"], state["stats"], state["query_event"]
    na = state.get("news_analysis") or {}
    cc = (state.get("critique") or {}).get("counter_case") or {}
    rep = state.get("report") or {}
    market_id = next((fid for fid, fact in facts.items() if fact.get("key") == "mkt5"), None)
    similar = state.get("similar") or []
    path_fig = charts.car_path(similar, state.get("actual_outcome"), light=True, palette=palette)
    bar_fig = charts.mean_bars(st, light=True, palette=palette)
    try:
        from src.analysis.datastore import get_store
        data_date = get_store().cal.last().strftime("%Y-%m-%d")
    except Exception:
        data_date = ""
    return TEMPLATE.render(
        style=Path(__file__).with_name("report.css").read_text(encoding="utf-8"),
        palette=palette, mock=config.LLM_PROVIDER == "mock", synthetic=config.IS_SYNTHETIC,
        q=q, event_name=TYPE_KO.get(q["event_type"], q["event_type"]), event_detail=C.event_detail(q),
        generated=datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M"), data_date=data_date,
        headline=C.render_refs(rep.get("headline", ""), facts, sources),
        summary=C.render_refs(rep.get("summary", ""), facts, sources),
        kpis=C.kpi_cards(fc, st), news_summary=na.get("summary_ko", ""),
        key_points=na.get("key_points") or [],
        level_note=C.level_note(st), similar_count=len(similar), similar_table=C.similar_table(similar, palette),
        path_chart=_chart_html(path_fig, include_library=True),
        bars_chart=_chart_html(bar_fig, include_library=False),
        base_table=C.base_rate_table(st, palette),
        bull=C.factor_list(fc.get("bull_factors"), facts, sources),
        bear=C.factor_list(fc.get("bear_factors"), facts, sources),
        base_rate=C.render_refs(fc.get("base_rate_text", ""), facts, sources),
        market_return=C.render_refs(f"[{market_id}]", facts, sources) if market_id else "",
        lean_reason=C.render_refs((fc.get("lean_reason") or {}).get("text", ""), facts, sources),
        scenarios=C.scenario_cards(fc.get("scenarios"), facts, sources, len(sources)),
        counter=C.factor_list(cc.get("arguments"), facts, sources),
        regime=C.factor_list(cc.get("regime_differences"), facts, sources),
        cex=", ".join(f"{c['t0']} {c['label']}" for c in state.get("counterexamples") or []),
        issues=C.issues_box(state.get("unresolved") or []),
        limits=limitations(state), actual=actual_html(state.get("actual_outcome") or {}),
        facts_table=C.facts_table(facts), sources=C.sources_panel(sources), disclaimer=config.DISCLAIMER,
    )
