"""시연용 종목과 가격 데이터 범위를 넘은 발표를 확인한다."""

from types import SimpleNamespace

import pandas as pd
import pytest

from src import scenarios
from src.agents import graph
from src.agents.nodes import news_agent
from src.agents.schemas import NewsAnalysis
from src.briefing import impact, pipeline
from src.briefing.storage import Profile
from src.data.calendar import TradingCalendar


def test_demo_article_only_lists_its_cached_ticker():
    sample = pipeline.examples()[-1]
    profile = Profile(tickers=["AMD", "NVDA"])
    edition = pipeline.build([sample], profile, None)
    (card,) = pipeline.filtered(edition.cards, "금융 분석 가능", {})
    assert card["targets"] == ["NVDA"]
    assert "AMD" not in " ".join(card["why"])
    # 같은 기사를 실제 피드에서 수집했다면 AMD도 관련 종목이다.
    live = impact.assess(dict(sample, provider="gdelt"), profile)
    assert live["targets"] == ["AMD", "NVDA"]


def test_no_uncached_ticker_in_demo_count_or_filter():
    profile = Profile(tickers=["AMD"], sectors=["AI"])
    edition = pipeline.build([pipeline.examples()[-1]], profile, None)
    assert not pipeline.filtered(edition.cards, "금융 분석 가능", {})
    assert "NVDA" in edition.cards[0]["hold"]
    assert any("0건" in count for step, count in edition.steps if step == "금융 후보")


@pytest.fixture
def calendar(monkeypatch):
    store = SimpleNamespace(
        cal=TradingCalendar(["2026-12-04", "2026-12-07", "2026-12-11"]),
        events=pd.DataFrame(columns=["event_type", "ticker", "announced_date"]),
    )
    monkeypatch.setattr(news_agent, "get_store", lambda: store)


@pytest.mark.parametrize("scenario", ["custom", "briefing/fomc"])
def test_late_article_stops_before_model_call(calendar, monkeypatch, scenario):
    def unexpected(*args, **kwargs):
        pytest.fail("가격을 확인할 수 없는 발표에 모델 요청이 발생했습니다.")

    monkeypatch.setattr(news_agent, "complete_json", unexpected)
    state = graph.initial_state(
        [{"title": "FOMC cuts rates", "published_at": "2026-12-15"}],
        "NVDA", mode="live", scenario=scenario,
    )
    ((node, _, result),) = graph.stream(state)
    assert node == "news_agent" and result["status"] == "withheld"
    assert "query_event" not in result and "forecast" not in result
    message = result["trace"][-1]["message"]
    assert "2026-12-11" in message and "2026-12-15" in message and "갱신" in message


@pytest.mark.parametrize("day", ["", "잘못된 날짜", "2012-01-01"])
def test_invalid_or_missing_date_does_not_use_latest_price(calendar, monkeypatch, day):
    monkeypatch.setattr(news_agent, "complete_json", lambda *a, **kw: pytest.fail("모델 요청"))
    result = news_agent.run(graph.initial_state([{"title": "FOMC cuts rates"}], "NVDA", t0_hint=day))
    assert result["status"] == "withheld" and "발표일" in result["trace"][0]["message"]


@pytest.mark.parametrize(("day", "expected"), [("2026-12-05", "2026-12-07"), ("2026-12-11", "2026-12-11")])
def test_valid_t0_preserves_weekend_and_last_day(calendar, monkeypatch, day, expected):
    def mock(*args, **kwargs):
        return SimpleNamespace(data=kwargs["mock_fn"](), cached=True, tokens=0, model="mock")

    monkeypatch.setattr(news_agent, "complete_json", mock)
    state = graph.initial_state([{"title": "FOMC cuts rates"}], "NVDA", t0_hint=day)
    result = news_agent.run(state)
    assert result["status"] == "ok" and result["query_event"]["t0"] == expected


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [("nvda_remote_access", "원격"), ("nvda_h200_ease", "건별"), ("fomc_latest", "기준금리"),
     ("aapl_earnings_latest", "주당순이익")],
)
def test_demo_news_explains_scenario_in_korean(synthetic_store, scenario, expected):
    inp = scenarios.to_inputs(scenarios.by_id(scenario), synthetic_store)
    state = graph.initial_state(inp["news"], inp["ticker"])
    result = NewsAnalysis.model_validate(news_agent._mock(state["input_news"], inp["ticker"]))
    text = " ".join([result.summary_ko, *result.key_points])
    assert text.startswith("시연") and expected in text and "MOCK" not in text
