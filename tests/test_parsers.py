"""외부 API 응답 파싱 테스트(가짜 응답으로, 네트워크 없이)."""
import json

import pandas as pd
import pytest

import config
from src.data import alphavantage, edgar, events_builder as eb, fred, news
from src.data.calendar import TradingCalendar


class Resp:
    def __init__(self, text="", js=None):
        self.text = text
        self._js = js

    def json(self):
        return self._js


@pytest.fixture
def raw_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RAW_DIR", tmp_path)
    return tmp_path


def test_fred_fomc_effective_date_shifted(raw_tmp, monkeypatch):
    csv = "observation_date,DFEDTARU\n" + "\n".join(
        [f"2024-12-{d:02d},4.75" for d in range(10, 19)] + [f"2024-12-{d:02d},4.50" for d in range(19, 24)]
        + ["2020-03-13,1.75", "2020-03-14,1.75", "2020-03-15,1.75", "2020-03-16,0.25", "2020-03-17,0.25"])
    monkeypatch.setattr(fred, "get", lambda *a, **k: Resp(text=csv))
    days = pd.bdate_range("2020-03-02", "2024-12-31")
    ev = fred.fomc_events(TradingCalendar(days))
    dec = ev[ev["rate_after"] == 4.5].iloc[0]
    assert dec["announced_date"] == "2024-12-18" and dec["action"] == "cut" and dec["size_bp"] == 25
    # 2020년 사건은 EVENT_START(2016) 이후라 포함, 일요일 긴급 인하는 override
    mar = ev[ev["announced_date"] == "2020-03-15"].iloc[0]
    assert mar["session"] == "post" and mar["size_bp"] == 150


def test_edgar_item_202_parsed_as_eastern(raw_tmp, monkeypatch):
    js = {"filings": {"recent": {
        "accessionNumber": ["0001045810-24-000316", "0001045810-24-000300"],
        "filingDate": ["2024-11-20", "2024-10-01"],
        "acceptanceDateTime": ["2024-11-20T16:21:56.000Z", "2024-10-01T08:00:00.000Z"],
        "form": ["8-K", "8-K"], "items": ["2.02,9.01", "5.02"],
        "primaryDocument": ["nvda-20241120.htm", "x.htm"]}, "files": []}}
    monkeypatch.setattr(config, "SEC_USER_AGENT", "test test@example.com")
    monkeypatch.setattr(edgar, "get", lambda *a, **k: Resp(js=js))
    df = edgar.earnings_filings("NVDA")
    assert len(df) == 1
    r = df.iloc[0]
    assert r["announced_date"] == "2024-11-20" and r["announced_time_et"] == "16:21"
    assert r["source_url"].endswith("/000104581024000316/nvda-20241120.htm")


def test_alphavantage_earnings_and_join(raw_tmp, monkeypatch):
    js = {"symbol": "NVDA", "quarterlyEarnings": [
        {"fiscalDateEnding": "2024-10-31", "reportedDate": "2024-11-20", "reportedEPS": "0.81",
         "estimatedEPS": "0.75", "surprise": "0.06", "surprisePercentage": "8.0", "reportTime": "post-market"}]}
    monkeypatch.setattr(config, "ALPHAVANTAGE_API_KEY", "x")
    monkeypatch.setattr(alphavantage, "get", lambda *a, **k: Resp(js=js))
    monkeypatch.setattr(alphavantage.time, "sleep", lambda s: None)
    av = alphavantage.earnings("NVDA")
    filings = pd.DataFrame([{"ticker": "NVDA", "announced_date": "2024-11-20", "announced_time_et": "16:21",
                             "accessionNumber": "a", "source_url": "u"}])
    cal = TradingCalendar(pd.bdate_range("2024-11-01", "2024-12-31"))
    rows = eb.build_earnings(filings, av, cal)
    a = json.loads(rows[0]["attrs_json"])
    assert a["surprise_class"] == "beat" and rows[0]["t0"] == "2024-11-21" and rows[0]["session"] == "post"


def test_alphavantage_rate_limit_not_cached(raw_tmp, monkeypatch):
    monkeypatch.setattr(config, "ALPHAVANTAGE_API_KEY", "x")
    monkeypatch.setattr(alphavantage.time, "sleep", lambda s: None)
    monkeypatch.setattr(alphavantage, "get", lambda *a, **k: Resp(js={"Information": "rate limit 25/day"}))
    with pytest.raises(Exception):
        alphavantage.earnings("AMD")
    assert not (raw_tmp / "av_earnings_AMD.json").exists()


def test_gdelt_parse_and_dedup(monkeypatch):
    js = {"articles": [
        {"url": "https://a.com/1", "title": "US tightens AI chip export rules", "seendate": "20261116T183000Z",
         "domain": "a.com"},
        {"url": "https://b.com/2", "title": "US tightens AI chip export rules!", "seendate": "20261116T190000Z",
         "domain": "b.com"},
        {"url": "https://c.com/3", "title": "Fed holds rates steady", "seendate": "20261210T190000Z", "domain": "c.com"}]}
    monkeypatch.setattr(news, "get", lambda *a, **k: Resp(js=js))
    monkeypatch.setattr(news.time, "sleep", lambda s: None)
    items = news.fetch_gdelt("x")
    assert items[0]["published_at_utc"] == "2026-11-16T18:30:00Z"
    assert len(news.dedup(items)) == 2


def test_yfinance_frame_conversion(monkeypatch):
    from src.data import prices
    idx = pd.bdate_range("2024-01-02", periods=3)
    cols = pd.MultiIndex.from_product([["NVDA", "SPY"], ["Open", "High", "Low", "Close", "Volume"]])
    df = pd.DataFrame(1.0, index=idx, columns=cols)
    import yfinance
    monkeypatch.setattr(yfinance, "download", lambda *a, **k: df)
    out = prices._from_yfinance(["NVDA", "SPY"], "2024-01-01")
    assert set(out["ticker"]) == {"NVDA", "SPY"} and len(out) == 6


def test_export_csv_verified_filter():
    df_all = eb.load_export_csv(include_unverified=True)
    df_ok = eb.load_export_csv(include_unverified=False)
    assert len(df_all) > len(df_ok)
    assert df_ok["verified_bool"].all()
    assert (df_ok["source_url"] != "").all()  # 확인된 행은 모두 출처 URL이 있어야 함
