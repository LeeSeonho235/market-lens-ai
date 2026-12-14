import pandas as pd
from src.agents.nodes.news_agent import _match_db_event
from src.analysis.backtest import summarize


def test_future_announcement_is_not_a_match(synthetic_store):
    match = _match_db_event(synthetic_store, "export_control", "NVDA", "2026-11-14")
    assert match is None
    same = _match_db_event(synthetic_store, "export_control", "NVDA", "2026-11-16")
    assert same["event_id"] == "XC-2026-11-16"


def test_equal_comparison_population():
    pred = pd.DataFrame({
        "event_type": ["earnings"] * 4, "pred": [1, 0, -1, 1],
        "actual": [.1, .2, .1, .1], "actual_sign": [1, 1, 1, 1],
        "momentum": [-1, 1, None, 0],
    })
    row = summarize(pred).iloc[0]
    assert (row["예측 수"], row["비교 수"], row["커버리지"]) == (3, 1, .75)
    assert row["MARKET LENS 적중률"] == row["기준: 항상 상승"] == 1
    assert row["기준: 모멘텀"] == 0
