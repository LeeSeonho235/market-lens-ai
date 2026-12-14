"""보고서와 앱이 공유하는 링크, 표, 출처 및 시연 표시 검증."""

from src import scenarios
from src.agents import graph
from src.report.render import render
from src.ui import components


def test_report_escapes_untrusted_text_and_keeps_evidence(synthetic_store):
    inp = scenarios.to_inputs(scenarios.by_id("nvda_remote_access"), synthetic_store)
    state = graph.run(graph.initial_state(
        inp["news"], inp["ticker"], scenario=inp["scenario"], t0_hint=inp["t0_hint"]
    ))
    assert state["status"] == "ok"
    state["counterexamples"] = [{"t0": "2020-03-02", "label": "<em>label</em>"}]
    state["query_event"]["ticker"] = "</title><em>ticker</em>"
    state["news_analysis"]["summary_ko"] = "<em>article</em> & text"
    state["report"]["summary"] = "[F1] [S1] <em>summary</em>"
    state["sources"]["S1"]["url"] = ""
    doc = render(state, palette="kr")
    assert all(f'id="s{i}"' in doc for i in range(1, 12))
    assert "모의 LLM" in doc and "합성 데이터" in doc and "용어 쉽게 보기" in doc
    assert 'href="#fact-F1"' in doc and 'id="fact-F1"' in doc
    for text in ["label", "ticker", "article", "summary"]:
        assert f"&lt;em&gt;{text}&lt;/em&gt;" in doc
    assert "&amp;amp; text" not in doc
    assert 'href=""' not in doc and '<script src=' not in doc
    assert '<body class="kr">' in doc and "Plotly.newPlot" in doc


def test_source_text_remains_when_link_is_invalid():
    sources = {
        "S1": {"title": "주소 없음", "url": ""},
        "S2": {"title": "지원하지 않는 주소", "url": "data:text/plain,example"},
        "S3": {"title": "A & B", "url": "https://example.com/?a=1&b=2"},
    }
    refs = components.render_refs("[S1] [S2] [S3]", {}, sources)
    extra = components.factor_list([{"text": "설명", "refs": list(sources)}], {}, sources)
    panel = components.sources_panel(sources)
    for html in (refs, extra, panel):
        assert html.count("<a ") == 1
        assert 'href="https://example.com/?a=1&amp;b=2"' in html
        assert 'rel="noopener noreferrer"' in html
        assert "data:text" not in html
    assert "주소 없음" in panel and "지원하지 않는 주소" in panel


def test_similarity_column_only_when_measured():
    row = {"title": "발표", "t0": "2026-01-02", "source_url": "file:///example"}
    unranked = components.similar_table([row])
    assert "유사도" not in unranked and "file:///" not in unranked
    mixed = components.similar_table([row, {**row, "score": 0}])
    assert "유사도" in mixed and "<td>0.00</td>" in mixed and "<td>—</td>" in mixed
