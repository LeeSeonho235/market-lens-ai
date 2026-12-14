"""FRED: 기준금리 변경(FOMC) 사건과 시장 환경 지표.

키 없이 fredgraph CSV를 쓴다.
주의: DFEDTARU 가 바뀐 날은 보통 발표 '다음 날'인 발효일이다.
그래서 직전 거래일을 발표일로 잡고, 긴급 결정은 OVERRIDES로 직접 고친다.
"""
from __future__ import annotations

import io
import logging

import pandas as pd

import config
from src.data.calendar import TradingCalendar
from src.data.http import cached_text, get

log = logging.getLogger(__name__)
URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
CONTEXT_SERIES = ["DFF", "DGS10", "VIXCLS"]

# 발효일 -> (실제 발표일, 세션). 2020-03-15(일) 긴급 인하는 일요일 저녁 발표 → T0=03-16
OVERRIDES = {
    "2020-03-04": ("2020-03-03", "intraday"),
    "2020-03-16": ("2020-03-15", "post"),
}


def series(series_id: str, refresh: bool = False) -> pd.Series:
    text = cached_text(f"fred_{series_id}.csv",
                       lambda: get(URL, params={"id": series_id}).text, refresh=refresh)
    df = pd.read_csv(io.StringIO(text))
    date_col = "observation_date" if "observation_date" in df.columns else df.columns[0]
    s = pd.to_numeric(df[series_id], errors="coerce")
    s.index = pd.to_datetime(df[date_col])
    return s.dropna()


def fomc_events(cal: TradingCalendar, refresh: bool = False) -> pd.DataFrame:
    s = series("DFEDTARU", refresh=refresh)
    ch = s.diff()
    ch = ch[ch.fillna(0) != 0]
    rows = []
    prev_date, prev_dir = None, None
    for eff, delta in ch.items():
        eff_s = eff.strftime("%Y-%m-%d")
        if eff_s in OVERRIDES:
            ann, session = OVERRIDES[eff_s]
        else:
            b = cal.before(eff)
            ann, session = (b.strftime("%Y-%m-%d") if b is not None else eff_s), "intraday"
        action = "hike" if delta > 0 else "cut"
        size_bp = int(round(abs(delta) * 100))
        gap = (eff - prev_date).days if prev_date is not None else 9999
        cycle = "first" if (gap > 180 or prev_dir != action) else "continuation"
        prev_date, prev_dir = eff, action
        if ann < config.EVENT_START:
            continue
        rows.append({
            "announced_date": ann,
            "announced_time_et": "14:00" if session == "intraday" else "",
            "session": session,
            "action": action,
            "size_bp": size_bp,
            "cycle_position": cycle,
            "rate_after": float(s.loc[eff]),
            "rate_before": float(s.loc[eff] - delta),
        })
    return pd.DataFrame(rows)


def context_frame(refresh: bool = False) -> pd.DataFrame:
    out = {}
    for sid in CONTEXT_SERIES:
        try:
            out[sid] = series(sid, refresh=refresh)
        except Exception as e:
            log.warning("FRED %s 실패: %s", sid, e)
    return pd.DataFrame(out).sort_index() if out else pd.DataFrame()
