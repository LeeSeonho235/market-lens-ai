"""데이터 전체 구축: 가격 → 사건(실적·FOMC·수출 규제) → 사건 수익률 → DB.

사용법
    python scripts/build_all.py              # 실제 데이터 (네트워크·API 키 필요)
    python scripts/build_all.py --refresh    # 원본 캐시(data/raw) 무시하고 다시 받기
    DATA_MODE=synthetic python scripts/build_all.py   # 합성 데이터(개발용)
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

import config  # noqa: E402
from src import db  # noqa: E402
from src.analysis import datastore  # noqa: E402
from src.analysis.event_study import compute_event_returns  # noqa: E402
from src.data import events_builder as eb  # noqa: E402
from src.data import prices as P  # noqa: E402
from src.data.calendar import TradingCalendar  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("build_all")


def step_prices(refresh: bool) -> pd.DataFrame:
    if config.IS_SYNTHETIC:
        from src.data import synthetic
        df = synthetic.make_prices()
        P.save_prices(df)
        return df
    if config.PRICES_CSV.exists() and not refresh:
        log.info("가격: 기존 %s 사용 (--refresh 로 다시 받기)", config.PRICES_CSV.name)
        return P.load_prices_long()
    df = P.download_prices()
    P.save_prices(df)
    return df


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--skip-earnings", action="store_true", help="EDGAR/AV 실적 단계 건너뛰기")
    args = ap.parse_args()

    log.info("DATA_MODE=%s, DB=%s", config.DATA_MODE, db.db_path())
    db.init_db()
    db.set_meta("data_mode", config.DATA_MODE)

    # 1) 가격
    prices = step_prices(args.refresh)
    wide = P.to_wide(prices)
    issues = P.split_continuity_issues(wide[[c for c in wide.columns if c in config.TICKERS]])
    if issues:
        log.warning("일간 ±40%% 초과 수익률 %d건(수정주가 확인 필요): %s", len(issues), issues[:5])
    cal = TradingCalendar(wide[config.MARKET].dropna().index)
    db.replace_table(prices[["ticker", "date", "adj_close", "close", "volume"]], "prices")
    log.info("가격: %s ~ %s, %d개 종목", cal.index[0].date(), cal.last().date(), wide.shape[1])

    rows: list[dict] = []
    # 2) 실적
    if not args.skip_earnings:
        try:
            if config.IS_SYNTHETIC:
                from src.data import synthetic
                filings, av = synthetic.make_earnings(cal.index)
            else:
                from src.data import alphavantage, edgar
                av_parts = []
                for t in config.TICKERS:
                    try:
                        av_parts.append(alphavantage.earnings(t, refresh=args.refresh))
                    except Exception as e:
                        log.warning("Alpha Vantage EARNINGS %s 실패(서프라이즈 없이 진행): %s", t, e)
                av = pd.concat(av_parts, ignore_index=True) if av_parts else pd.DataFrame()
                try:
                    filings = pd.concat([edgar.earnings_filings(t, refresh=args.refresh)
                                         for t in config.TICKERS], ignore_index=True)
                except Exception as e:
                    log.warning("EDGAR 실패 → Alpha Vantage 발표일로 대체: %s", e)
                    filings = alphavantage.filings_from_earnings(av, since=str(cal.index[0].date()))
                    if filings.empty:
                        raise
            er_rows = eb.build_earnings(filings, av, cal)
            rows += er_rows
            log.info("실적 사건: %d건", len(er_rows))
        except Exception as e:
            log.error("실적 단계 실패: %s", e)

    # 3) FOMC
    try:
        if config.IS_SYNTHETIC:
            from src.data import synthetic
            fomc = synthetic.make_fomc()
        else:
            from src.data import fred
            fomc = fred.fomc_events(cal, refresh=args.refresh)
        f_rows = eb.build_fomc(fomc, cal)
        rows += f_rows
        log.info("FOMC 사건: %d건", len(f_rows))
    except Exception as e:
        log.error("FOMC 단계 실패: %s", e)

    # 4) 수출 규제
    xc = eb.load_export_csv()
    x_rows = eb.build_export(xc, cal)
    rows += x_rows
    log.info("수출 규제 사건: %d건 (미확인 포함=%s)", len(x_rows), config.INCLUDE_UNVERIFIED_EXPORT)

    events = eb.to_frame(rows)
    db.replace_table(events, "events")

    # 5) 사건 수익률
    er = compute_event_returns(events, wide, cal)
    db.replace_table(er, "event_returns")
    log.info("사건 수익률: %d행 (CAR5 계산 가능 %d행)", len(er), er["car5"].notna().sum() if len(er) else 0)

    # 6) 시장 환경 지표
    try:
        if config.IS_SYNTHETIC:
            from src.data import synthetic
            ctx = synthetic.make_context(cal.index)
        else:
            from src.data import fred
            ctx = fred.context_frame(refresh=args.refresh)
        datastore.save_context(ctx)
    except Exception as e:
        log.warning("시장 환경 지표 실패: %s", e)

    db.set_meta("built_at", pd.Timestamp.now(tz="Asia/Seoul").strftime("%Y-%m-%d %H:%M"))
    db.set_meta("price_last_date", cal.last().strftime("%Y-%m-%d"))
    summary = events.groupby("event_type").size().to_dict()
    db.set_meta("event_counts", summary)
    log.info("완료: %s", summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
