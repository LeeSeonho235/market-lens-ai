import pytest

import config
from src import scenarios
from src.agents import graph
from src.agents.schemas import ReportSummary
from src.briefing import pipeline, project, storage
from src.llm import client, usage


def test_start_signals_follow_actual_rewrite_and_cache(synthetic_store):
    inp = scenarios.to_inputs(
        scenarios.by_id("nvda_remote_access_inject"), synthetic_store
    )

    def initial(mode):
        return graph.initial_state(
            inp["news"],
            inp["ticker"],
            mode=mode,
            inject_error=True,
            t0_hint=inp["t0_hint"],
        )

    graph.run(initial("live"))
    started = []
    updates = list(
        graph.stream(
            initial("demo"),
            on_start=lambda node, acc: started.append((node, len(acc["trace"]))),
        )
    )
    assert started == [(node, i) for i, (node, _, _) in enumerate(updates)]
    trace = updates[-1][-1]["trace"]
    assert trace[3]["next_node"] == "forecast_agent" and trace[3]["badges"] == [
        "C1",
        "C3",
    ]
    assert trace[-1]["next_node"] is None
    assert all(e["elapsed_ms"] >= 0 and e["usage"]["tools"] for e in trace)
    total = usage.totals([e["usage"] for e in trace])
    assert (
        total["calls"] == 0 and total["estimated_usd"] == 0 and total["cache_hits"] == 6
    )


def test_cost_requires_both_rates_and_usage(monkeypatch):
    monkeypatch.setenv("LLM_INPUT_USD_PER_MILLION", "2")
    monkeypatch.setenv("LLM_OUTPUT_USD_PER_MILLION", "5")
    with usage.measure() as row:
        usage.generation("example", "test", "calls")
        usage.received(100, 80)
    assert row["estimated_usd"] == pytest.approx(0.00026)
    with usage.measure() as missing:
        usage.generation("example", "test", "calls")
        usage.finish(missing)
    assert usage.totals([row, missing])["estimated_usd"] is None


def test_private_contact_blocks_live_request(monkeypatch):
    monkeypatch.setattr(client, "_cache_get", lambda key: None)
    monkeypatch.setattr(config, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(client, "_call_openai", lambda *a: pytest.fail("must not send"))
    with pytest.raises(client.LLMError, match="전송을 중단") as error:
        client.complete_json("news", "test", "person@example.invalid", ReportSummary)
    assert "person@" not in str(error.value)


def test_edition_filters_real_inventory_and_feedback(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    items = pipeline.examples()
    edition = pipeline.build(items, storage.SAMPLE, project.scan())
    cards = edition.cards
    assert cards[0]["evidence"]["calls"]
    storage.mark(cards[0]["key"], "hidden")
    storage.mark(cards[1]["key"], "read")
    groups = {
        k: pipeline.filtered(cards, k, storage.feedback()) for k in pipeline.FILTERS
    }
    assert groups["관심 없음"] == cards[:1] and cards[1] not in groups["읽지 않음"]
    assert groups["금융 분석 가능"][0]["targets"] == ["NVDA"]
    assert all(c["priority"] == "P0" for c in groups["우선 확인"])
