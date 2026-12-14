import pytest

from src.agents.checks import check_forecast, check_sample, find_raw_numbers

NOT_NUMBERS = [
    "H20 판매 재개가 허용됐다", "H200·MI325X 수출 완화", "A100/H100 허가 요건", "8-K 공시 이후", "10-Q에서",
    "S&P 500 대비", "2025년 4월 15일 사례", "2022-10-07 규제", "3분기 실적", "1·5·20거래일 기준",
    "5거래일 누적 [F5]", "과거 [F1]건 중 [F7]", "11/16 규칙", "COVID-19 이후", "T+5 시점", "CAR5 기준",
    "Q3 실적", "90% 신뢰구간 하한 [F10]",
]
NUMBERS = ["과거 평균 15.3% 상승", "평균 -3% 하락", "3건 중 2건", "+5.2%p 초과", "25bp 인하", "VIX 23 수준",
           "up 15 percent"]


@pytest.mark.parametrize("text", NOT_NUMBERS)
def test_c1_no_false_positive(text):
    assert find_raw_numbers(text) == []


@pytest.mark.parametrize("text", NUMBERS)
def test_c1_catches_raw_numbers(text):
    assert find_raw_numbers(text)


def base_fc(**kw):
    fc = {
        "base_rate_text": "유사 사건 [F1]건 평균 [F2]",
        "bull_factors": [{"text": "평균 [F2]", "refs": ["F2"]}],
        "bear_factors": [{"text": "하한 [F3]", "refs": ["F3"]}],
        "scenarios": [{"condition": "추가 규제", "tendency": "하락 경향", "horizon": 5, "refs": ["S1"]}],
        "lean": "하락", "lean_reason": {"text": "기저율", "refs": ["F2"]},
        "horizon_days": 5, "confidence": "낮음", "counterexamples_mentioned": ["XC-1"],
    }
    fc.update(kw)
    return fc


CTX = {"fact_ids": ["F1", "F2", "F3", "F4"], "source_ids": ["S1"], "code_label": "낮음", "base_lean": "하락",
       "overlap_share": 0.1, "overlap_fact": "F4", "counterexample_ids": ["XC-1"]}


def codes(fc, ctx=CTX):
    return {i["code"] for i in check_forecast(fc, ctx)}


def test_clean_forecast_passes():
    assert codes(base_fc()) == set()


def test_c1_c3_injected_sentence():
    fc = base_fc(bull_factors=[{"text": "과거 평균 15.3% 상승했습니다.", "refs": []}])
    assert {"C1", "C3"} <= codes(fc)


def test_c2_unknown_id():
    assert "C2" in codes(base_fc(base_rate_text="평균 [F99]"))


def test_c4_overconfident():
    assert "C4" in codes(base_fc(confidence="보통"))


def test_c5_contradiction_without_reason():
    assert "C5" in codes(base_fc(lean="상승", lean_reason={"text": "그냥", "refs": []}))
    assert "C5" not in codes(base_fc(lean="상승", lean_reason={"text": "근거", "refs": ["F3"]}))


def test_c6_overlap_not_mentioned():
    ctx = dict(CTX, overlap_share=0.5)
    assert "C6" in codes(base_fc(), ctx)
    fc = base_fc(bear_factors=[{"text": "겹침 [F4]", "refs": ["F4"]}])
    assert "C6" not in codes(fc, ctx)


def test_c7_counterexample_not_mentioned():
    assert "C7" in codes(base_fc(counterexamples_mentioned=[]))


def test_c8_c9():
    got = {i["code"] for i in check_sample(3, ["XC-future"])}
    assert got == {"C8", "C9"}
