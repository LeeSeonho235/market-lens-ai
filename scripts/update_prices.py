"""가격 증분 업데이트 후 사건 수익률 재계산(시연 당일 아침용).

    python scripts/update_prices.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import db  # noqa: E402
from src.analysis.event_study import compute_event_returns  # noqa: E402
from src.data import prices as P  # noqa: E402
from src.data.calendar import TradingCalendar  # noqa: E402

import config  # noqa: E402


def main() -> int:
    n = P.update_prices_incremental()
    print(f"새 가격 행: {n}")
    long = P.load_prices_long()
    wide = P.to_wide(long)
    cal = TradingCalendar(wide[config.MARKET].dropna().index)
    db.replace_table(long[["ticker", "date", "adj_close", "close", "volume"]], "prices")
    events = db.read_df("SELECT * FROM events")
    er = compute_event_returns(events, wide, cal)
    db.replace_table(er, "event_returns")
    db.set_meta("price_last_date", cal.last().strftime("%Y-%m-%d"))
    print(f"가격 마지막 날짜: {cal.last().date()}, 사건 수익률 {len(er)}행 재계산")
    print("주의: 가격이 바뀌면 Fact 값과 프롬프트가 바뀌어 데모 캐시가 맞지 않을 수 있습니다 → build_demo_cache.py 재실행")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
