"""3개 사건 유형을 하나의 events 테이블로 모은다."""
from __future__ import annotations

import json
import logging

import numpy as np
import pandas as pd

import config
from src.data.calendar import TradingCalendar, align_t0, parse_time_et, session_from_time

log = logging.getLogger(__name__)

EVENT_COLUMNS = ["event_id", "event_type", "scope", "ticker", "announced_date", "announced_time_et",
                 "session", "time_known", "t0", "attrs_json", "title", "description",
                 "source_name", "source_url", "verified"]


def surprise_class(pct: float | None) -> str:
    if pct is None or (isinstance(pct, float) and np.isnan(pct)):
        return "unknown"
    if pct >= 2.0:
        return "beat"
    if pct <= -2.0:
        return "miss"
    return "inline"


def _row(**kw) -> dict:
    return {c: kw.get(c, "") for c in EVENT_COLUMNS}


# ------------------------------------------------------------------ earnings
def build_earnings(filings: pd.DataFrame, av: pd.DataFrame, cal: TradingCalendar) -> list[dict]:
    """filings: edgar.earnings_filings 결과(여러 종목), av: alphavantage.earnings 결과(여러 종목)."""
    rows = []
    for _, f in filings.iterrows():
        t = parse_time_et(f["announced_time_et"])
        session = session_from_time(t)
        t0, flags = align_t0(f["announced_date"], session, cal)
        if t0 is None:
            continue
        attrs = {"surprise_pct": None, "surprise_class": "unknown", "reported_eps": None,
                 "estimated_eps": None, "fiscal_date": None}
        if av is not None and len(av):
            cand = av[av["ticker"] == f["ticker"]].copy()
            if len(cand) and "reportedDate" in cand:
                dd = (pd.to_datetime(cand["reportedDate"]) - pd.Timestamp(f["announced_date"])).abs()
                cand = cand.assign(_dd=dd.dt.days).sort_values("_dd")
                best = cand.iloc[0]
                if best["_dd"] <= 3:
                    sp = best.get("surprisePercentage")
                    sp = None if pd.isna(sp) else float(sp)
                    attrs.update({
                        "surprise_pct": sp,
                        "surprise_class": surprise_class(sp),
                        "reported_eps": None if pd.isna(best.get("reportedEPS")) else float(best["reportedEPS"]),
                        "estimated_eps": None if pd.isna(best.get("estimatedEPS")) else float(best["estimatedEPS"]),
                        "fiscal_date": best.get("fiscalDateEnding"),
                    })
        sp_txt = f"{attrs['surprise_pct']:+.1f}%" if attrs["surprise_pct"] is not None else "미상"
        rows.append(_row(
            event_id=f"ER-{f['ticker']}-{f['announced_date']}",
            event_type="earnings", scope="ticker", ticker=f["ticker"],
            announced_date=f["announced_date"], announced_time_et=f["announced_time_et"],
            session=session, time_known=int(flags["time_known"]), t0=t0.strftime("%Y-%m-%d"),
            attrs_json=json.dumps(attrs, ensure_ascii=False),
            title=f"{config.COMPANY_NAMES[f['ticker']]} 실적 발표 (EPS 서프라이즈 {sp_txt})",
            description=f"{f['ticker']} earnings EPS surprise {attrs['surprise_class']} {sp_txt}",
            source_name=f.get("source_name") or "SEC EDGAR 8-K", source_url=f["source_url"], verified=1,
        ))
    return rows


# ------------------------------------------------------------------ fomc
def build_fomc(fomc: pd.DataFrame, cal: TradingCalendar) -> list[dict]:
    rows = []
    for _, r in fomc.iterrows():
        t0, flags = align_t0(r["announced_date"], r["session"], cal)
        if t0 is None:
            continue
        verb = "인상" if r["action"] == "hike" else "인하"
        attrs = {k: (r[k].item() if hasattr(r[k], "item") else r[k])
                 for k in ("action", "size_bp", "cycle_position", "rate_after", "rate_before")}
        rows.append(_row(
            event_id=f"FOMC-{r['announced_date']}", event_type="fomc", scope="market", ticker="",
            announced_date=r["announced_date"], announced_time_et=r["announced_time_et"],
            session=r["session"], time_known=int(flags["time_known"]), t0=t0.strftime("%Y-%m-%d"),
            attrs_json=json.dumps(attrs, ensure_ascii=False),
            title=f"FOMC 기준금리 {int(r['size_bp'])}bp {verb} (상단 {r['rate_after']:.2f}%)",
            description=f"FOMC federal funds target {r['action']} {int(r['size_bp'])}bp {r['cycle_position']}",
            source_name="FRED DFEDTARU", source_url="https://fred.stlouisfed.org/series/DFEDTARU",
            verified=1,
        ))
    return rows


# ------------------------------------------------------------------ export controls
def load_export_csv(include_unverified: bool | None = None) -> pd.DataFrame:
    include_unverified = config.INCLUDE_UNVERIFIED_EXPORT if include_unverified is None else include_unverified
    df = pd.read_csv(config.EXPORT_CONTROLS_CSV, dtype=str).fillna("")
    df["verified_bool"] = df["verified"].str.upper().isin(["TRUE", "1", "Y", "YES"])
    if not include_unverified:
        skipped = df[~df["verified_bool"]]
        if len(skipped):
            log.info("수출 규제 미확인 %d건 제외(INCLUDE_UNVERIFIED_EXPORT=False)", len(skipped))
        df = df[df["verified_bool"]]
    return df


def build_export(df: pd.DataFrame, cal: TradingCalendar) -> list[dict]:
    rows = []
    for _, r in df.iterrows():
        t0, flags = align_t0(r["announced_date"], r["session"] or "unknown", cal)
        if t0 is None:
            continue
        attrs = {
            "direction": r["direction"],
            "scope": r["scope"],
            "named_tickers": [x for x in r["named_tickers"].split(";") if x],
            "affected_tickers": [x for x in r["affected_tickers"].split(";") if x],
            "source_type": r["source_type"],
        }
        verb = "강화" if r["direction"] == "tighten" else "완화"
        rows.append(_row(
            event_id=f"XC-{r['announced_date']}", event_type="export_control", scope="market",
            ticker="", announced_date=r["announced_date"], announced_time_et="",
            session=r["session"] or "unknown", time_known=int(flags["time_known"]),
            t0=t0.strftime("%Y-%m-%d"), attrs_json=json.dumps(attrs, ensure_ascii=False),
            title=f"[수출 규제 {verb}] {r['title']}",
            description=f"US semiconductor export control {r['direction']} {r['scope']} {r['title']}",
            source_name="BIS/기업 공시/보도", source_url=r["source_url"],
            verified=int(r["verified_bool"]),
        ))
    return rows


def to_frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=EVENT_COLUMNS)
    df = df[df["t0"] >= config.EVENT_START]
    return df.drop_duplicates("event_id").sort_values("t0").reset_index(drop=True)
