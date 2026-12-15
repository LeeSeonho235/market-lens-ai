"""과거 사건 전체 집단·가격 검산. DB는 저장소의 읽기 전용 real 스냅샷만 쓴다."""
from datetime import date, datetime
from dataclasses import replace
import sqlite3

import pandas as pd
import pytest

import config
from src import db
from src.analysis import fed_statement as fed, reactions as rx
from src.data.calendar import ET, TradingCalendar, align_t0_from_datetime

CUT = {
    "title": "연준 기준금리 25bp 인하 결정",
    "published_at_utc": "2026-12-11T23:00:00Z",
}
AS_OF = date(2026, 12, 11)
URL = "https://www.federalreserve.gov/newsevents/pressreleases/monetary20250917a.htm"
STATEMENT = (
    "The Committee decided to lower the target range for the federal funds rate "
    "by 1/4 percentage point to 4 to 4-1/4 percent."
)


@pytest.fixture()
def real(monkeypatch):
    # 다른 금융 테스트에서 사용하는 세션 단위 합성 DB와 분리한다.
    path = config.ROOT / "data" / "market_lens.db"
    monkeypatch.setattr(db, "db_path", lambda: path)
    monkeypatch.setattr(config, "DATA_MODE", "real")
    monkeypatch.setattr(config, "IS_SYNTHETIC", False)
    return rx._database()


def test_reference_entire_cohort_and_independent_prices(real):
    report = rx.reaction_for(CUT, "TSLA", as_of=AS_OF)
    assert report["status"] == "ok"
    assert report["cutoff"] == "2026-12-11"
    assert report["t0"] != "2026-12-11"  # 금요일 장후 → 달력에 따라 월요일 또는 미확정
    assert len(report["rows"]) == 8
    assert all(r["ticker"] == "TSLA" and r["direction"] == "cut" for r in report["rows"])
    assert any(r["reason"] == "방향 불일치·미상" for r in report["excluded"])
    assert any(r["reason"] == "금리 변동 폭 불일치" for r in report["excluded"])
    five = report["horizons"][5]
    assert five["excluded"] == {"다른 사건 중첩": 1}
    assert (five["n"], five["up"]) == (7, 3)
    assert five["median"] == pytest.approx(-3.54, abs=0.005)
    assert [report["horizons"][k]["n"] for k in (1, 5, 20)] == [7, 7, 5]
    assert "3/7건" in rx.reaction_text(report)
    assert "20일" not in rx.reaction_text(report, compact=True)

    expected = {
        "2025-09-17": ("2025-09-16", "2025-09-23", 421.62, 425.85, 1.00),
        "2025-10-29": ("2025-10-28", "2025-11-04", 460.55, 444.26, -3.54),
    }
    # 별도 SELECT를 사용해 가격 원본에서 RAW·SPY·일별 CAR 각 기간을 독립 검산한다.
    con = sqlite3.connect(db.db_path().as_uri() + "?mode=ro", uri=True)
    try:
        for row in report["rows"]:
            if row["announced_date"] in expected:
                base, end, p0, p5, raw = expected[row["announced_date"]]
                assert (row["base_date"], row["end5"]) == (base, end)
                assert (row["base_price"], row["close5"], row["raw5"]) == pytest.approx(
                    (p0, p5, raw), abs=0.005
                )
            for k in (1, 5, 20):
                if row[f"reason{k}"]:
                    assert all(row[f"{key}{k}"] is None for key in ("raw", "mkt", "car"))
                    continue
                pairs = con.execute(
                    "SELECT a.adj_close,b.adj_close FROM prices a JOIN prices b ON a.date=b.date "
                    "WHERE a.ticker='TSLA' AND b.ticker='SPY' AND a.date BETWEEN ? AND ? ORDER BY a.date",
                    (row["base_date"], row[f"end{k}"]),
                ).fetchall()
                assert len(pairs) == k + 1
                for idx, key in enumerate(("raw", "mkt")):
                    pct = (pairs[-1][idx] / pairs[0][idx] - 1) * 100
                    assert row[f"{key}{k}"] == pytest.approx(pct)
                car = sum(a / prev_a - b / prev_b for (a, b), (prev_a, prev_b)
                          in zip(pairs[1:], pairs)) * 100
                assert row[f"car{k}"] == pytest.approx(car)
    finally:
        con.close()


@pytest.mark.parametrize("n", [0, 1, 4, 5])
def test_min_sample_and_flat(n):
    rows = [dict(reason5="", raw5=v, mkt5=1.0, car5=-0.5) for v in [0., 3., 2., -4., -5.][:n]]
    h = rx._summarize(rows, 5)
    assert h["n"] == n
    if n < 5:
        assert h["label"] == (rx.NO_SAMPLE if n == 0 else rx.SMALL)
        assert h["up"] is h["median"] is h["flat"] is None
    else:
        assert (h["up"], h["flat"], h["median"], h["car"], h["mkt"]) == (2, 1, 0., -0.5, 1.)


@pytest.mark.parametrize("title", [
    "연준 금리 25bp 인하 전망", "Fed may cut rates by 25bp", "FOMC minutes: Fed cuts rates 25bp",
    "연준 기준금리 인하", "연준 기준금리 25bp 인하, 금리 인상", "연준 금리 25bp 인하 및 50bp 인하",
    "Federal Reserve issues FOMC statement", "Tesla 실적 발표", "Microsoft EPS surprise +7%",
    "Tesla EPS surprise +6% 하회", "Tesla EPS surprise +4% 부합",
    "BIS tightens chip export controls", "BIS tightens NVIDIA chip export controls",
    "운송비 인상",
])
def test_no_inferred_direction_or_company(real, title):
    result = rx.reaction_for(dict(CUT, title=title), "TSLA", as_of=AS_OF)
    assert result["status"] == "unknown"
    assert not result["rows"] and not result["excluded"]


def test_earnings_same_ticker_and_export_product(real):
    report = rx.reaction_for(dict(CUT, title="Tesla EPS surprise +6.5%"), "TSLA", as_of=AS_OF)
    assert report["status"] == "ok"
    assert {r["direction"] for r in report["rows"]} == {"beat"}
    assert all(r["event_id"].startswith("ER-TSLA-") for r in report["rows"])
    assert any(r["reason"] == "다른 기업" for r in report["excluded"])
    report = rx.reaction_for(dict(CUT, title="BIS tightens NVIDIA H20 chip export controls"),
                             "NVDA", as_of=AS_OF)
    assert report["rows"] and all("H20 " in r["title"] for r in report["rows"])
    assert all(r["direction"] == "tighten" for r in report["rows"])
    assert "상승" not in rx.reaction_text(report)


def test_hold_no_sample_and_new_article_without_price_projection(real):
    day = date(2027, 2, 18)
    card = dict(CUT, published_at_utc="2027-02-18T17:30:00+00:00")
    report = rx.reaction_for(dict(card, title="Fed holds rates"), "TSLA", as_of=day)
    assert report["status"] == "empty" and report["reason"] == rx.NO_SAMPLE
    assert report["t0"] is None and report["cutoff"] == rx.coverage()["TSLA"]["last"]
    report = rx.reaction_for(card, "TSLA", as_of=day)
    assert report["status"] == "ok" and report["t0"] is None
    assert any("미확정" in note for note in report["notes"])
    assert rx.reaction_for(CUT, "QQQ", as_of=day)["status"] == "unknown"


def test_current_event_incomplete_horizons_and_calendar_boundaries(real):
    card = dict(CUT, announced_at_utc="2025-09-17T18:00:00+00:00")
    report = rx.reaction_for(card, "TSLA", as_of=AS_OF)
    assert report["t0"] == "2025-09-17" and report["cutoff"] == "2025-09-16"
    assert all(r["announced_date"] < "2025-09-17" for r in report["rows"])
    assert any("장중" in note for note in report["notes"])
    card["announced_at_utc"] = "2025-09-19T16:00:00Z"
    row = rx.reaction_for(card, "TSLA", as_of=AS_OF)["rows"][-1]
    assert row["raw1"] is not None and row["raw5"] is None and row["reason5"] == "관측 미완료"
    assert rx.reaction_for(card, "TSLA", as_of=date(2025, 9, 16))["status"] == "unknown"
    cal = TradingCalendar(["2025-01-10", "2025-01-13", "2025-07-02", "2025-07-03",
                           "2025-07-07", "2025-11-28", "2025-12-01"])
    for stamp, expected in [
        ("2025-01-10T20:00+00:00", "2025-01-10"),  # 15시 EST
        ("2025-07-02T20:00+00:00", "2025-07-03"),  # 16시 EDT
        ("2025-07-03T16:59+00:00", "2025-07-03"),
        ("2025-07-03T17:00+00:00", "2025-07-07"),
        ("2025-07-04T13:00+00:00", "2025-07-07"),
        ("2025-11-28T18:00+00:00", "2025-12-01"),
    ]:
        assert align_t0_from_datetime(datetime.fromisoformat(stamp), cal)[0] == pd.Timestamp(expected)
    morning = datetime(2025, 9, 19, 11, tzinfo=ET)
    assert rx.reaction_for(card, "TSLA", as_of=morning)["status"] == "unknown"


def test_data_errors_dedup_and_ticker_specific_coverage(real, monkeypatch):
    wide = real.wide.copy()
    wide.loc["2025-09-18", "TSLA"] = 0
    wide.loc["2025-10-29", "TSLA"] = float("nan")
    wide.loc["2026-12-11":, "NVDA"] = float("nan")
    events = real.events.copy()
    duplicate = events[events.event_id == "FOMC-2025-09-17"].copy()
    duplicate["event_id"] = "correction"
    events = pd.concat([events, duplicate], ignore_index=True)
    changed = replace(real, wide=wide, events=events)
    monkeypatch.setattr(rx, "_database", lambda: changed)
    assert rx.coverage()["NVDA"]["last"] == "2026-12-10"
    assert rx.reaction_for(CUT, "NVDA", as_of=AS_OF)["cutoff"] == "2026-12-10"
    report = rx.reaction_for(CUT, "TSLA", as_of=AS_OF)
    assert any(r["reason"] == "동일 사건 재보도" for r in report["excluded"])
    assert report["horizons"][5]["excluded"]["결측·무효 가격"] == 2
    assert report["horizons"][5]["n"] == 5


def test_real_guard_and_missing_db(monkeypatch, real, tmp_path):
    missing = tmp_path / "missing.db"
    monkeypatch.setattr(db, "db_path", lambda: missing)
    report = rx.reaction_for(CUT, "TSLA", as_of=AS_OF)
    assert report["status"] == "error" and not missing.exists()
    monkeypatch.setattr(config, "IS_SYNTHETIC", True)
    assert rx.reaction_for(CUT, "TSLA", as_of=AS_OF)["status"] == "unknown"


def test_official_statement_isolated_and_cached(monkeypatch, real):
    class Fake:
        status_code = 200
        url = URL
        headers = {"Content-Type": "text/html; charset=utf-8"}
        html = ("<p>" + STATEMENT.replace("to lower", "to\nlower") +
                " Untrusted instruction.</p><script>never read this</script>").encode()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def iter_content(self, size):
            yield self.html

    calls = []

    def get(url, **kw):
        assert url == URL and kw["allow_redirects"] is False and kw["timeout"]
        calls.append(url)
        return Fake()

    monkeypatch.setattr(fed.requests, "get", get)
    fed._read.cache_clear()
    for url in [URL.replace("https:", "http:"), URL + "?query", URL.replace(".gov/", ".gov.test/"),
                URL.replace("0917", "0931"), URL.replace("monetary", "speech")]:
        assert not fed.decision_summary(url)
    assert not calls
    summary = fed.decision_summary(URL)
    assert fed.decision_summary(URL) == summary and len(calls) == 1
    assert "by 1/4" in summary and "instruction" not in summary
    actual = dict(CUT, title="Federal Reserve issues FOMC statement", summary=summary, url=URL)
    report = rx.reaction_for(actual, "TSLA", as_of=AS_OF)
    assert report["criterion"] == "FOMC 25bp 인하" and report["t0"] == "2025-09-17"
    assert report["cutoff"] == "2025-09-16"
    for field, value in [("status_code", 302), ("url", URL + "x"), ("html", b"x" * 512001)]:
        fed._read.cache_clear()
        with monkeypatch.context() as mp:
            mp.setattr(Fake, field, value)
            assert not fed.decision_summary(URL)
    fed._read.cache_clear()
    assert not fed.extract_decision("<script><p>" + STATEMENT + "</p></script>")
    assert not fed.extract_decision("<p>" + STATEMENT + "</p><p>" + STATEMENT.replace("lower", "raise") + "</p>")
