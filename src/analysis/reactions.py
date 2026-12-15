"""기사별 실제 과거 반응. 웹과 Telegram이 같은 전체 집단을 읽는 순수 로컬 경로."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from datetime import date, datetime
from functools import lru_cache
import json
from math import isclose, isfinite
from pathlib import Path
import re
import sqlite3
from statistics import median

import pandas as pd

import config
from src import db
from src.analysis.datastore import Store
from src.analysis.event_study import daily_returns, window_stats
from src.analysis.reaction_evidence import Evidence, Insufficient, classify
from src.analysis.similarity import PRIMARY
from src.data.calendar import (
    ET, TradingCalendar, align_t0, close_time_et, parse_time_et,
    session_from_time, to_et,
)
from src.data.events_builder import surprise_class
from src.data.prices import to_wide

NO_SAMPLE = "비교 가능한 과거 사례 없음"
SMALL = "표본 부족"


def _database() -> Store:
    if config.IS_SYNTHETIC or config.DATA_MODE != "real":
        raise Insufficient("실제 가격 이력만 지원")
    path = Path(db.db_path()).resolve()
    return _load(path, path.stat().st_mtime_ns)


@lru_cache(maxsize=2)
def _load(path: Path, revision: int) -> Store:
    # 웹 분석 캐시, 시나리오, 별도 CSV가 없어도 동작한다. 없으면 빈 DB를 만들지 않는다.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as con:
        mode = con.execute("SELECT value FROM meta WHERE key='data_mode'").fetchone()
        if not mode or json.loads(mode[0]) != "real":
            raise Insufficient("DB의 실제 데이터 여부 미확인")
        events = pd.read_sql_query("SELECT * FROM events ORDER BY announced_date, event_id", con)
        returns = pd.read_sql_query("SELECT * FROM event_returns", con)
        prices = pd.read_sql_query("SELECT ticker,date,adj_close FROM prices", con)
    events["attrs"] = events["attrs_json"].map(json.loads)
    wide = to_wide(prices)
    # SPY의 값이 빠진 세션도 건너뛰어 기간을 늘리지 않는다.
    cal = TradingCalendar(prices.date)
    wide = wide.reindex(cal.index)
    if config.MARKET not in wide or wide.empty:
        raise ValueError("시장 데이터 오류")
    return Store(events, returns, wide, cal, pd.DataFrame())


def _available(store, ticker):
    if ticker not in store.wide:
        return store.wide.index[:0]
    px = store.wide[[ticker, config.MARKET]]
    return px.index[(px.gt(0) & px.lt(float("inf"))).all(axis=1)]


def coverage() -> dict:
    """DB에서 읽은 종목별 실제 가격 범위. 비거래일이나 미래 가격은 생성하지 않는다."""
    try:
        store = _database()
        out = {}
        for ticker, subset in store.returns.groupby("ticker"):
            dates = _available(store, ticker)
            if len(dates):
                events = store.events[store.events.event_id.isin(subset.event_id)]
                types = {e.event_type for e in events.itertuples()
                         if e.verified and (e.event_type != "export_control"
                                            or ticker in (e.attrs.get("affected_tickers") or []))}
                out[ticker] = dict(first=str(dates[0].date()), last=str(dates[-1].date()),
                                   types=sorted(types))
        return out
    except Exception:
        return {}


def _boundaries(store, ticker, evidence: Evidence, as_of, notes):
    dates = _available(store, ticker)
    if not len(dates):
        raise Insufficient("해당 종목과 SPY의 공통 유효 가격 없음")
    day, instant = evidence.day, evidence.instant
    if evidence.is_proxy:
        notes.append("실제 발표 시각 미확인 · 발행 시각을 기준으로 비교")
    if instant is None:
        notes.append("발표 시각 미상 · 해당 날짜의 장전 기준을 적용")
    session = session_from_time(instant.time() if instant else None, day)
    if session == "intraday":
        notes.append("장중 발표일의 일봉에는 발표 전 움직임도 포함")
    t0, _ = align_t0(day, session, store.cal)
    if t0 is None:
        notes.append("거래일 자료 범위 밖 · 현재 사건의 T0 미확정")
    limit = pd.Timestamp(day)
    if session == "post":
        limit += pd.Timedelta(days=1)
    # as_of가 날짜면 해당 날짜의 종가까지, 시각이면 이미 끝난 장만 이용한다.
    if isinstance(as_of, datetime):
        current = to_et(as_of)
        end = pd.Timestamp(current.date())
        if current.time() >= close_time_et(current.date()):
            end += pd.Timedelta(days=1)
        if (instant and instant > current) or day > current.date():
            raise Insufficient("분석 시점 이후 발표")
    else:
        if day > as_of:
            raise Insufficient("분석 시점 이후 발표")
        end = pd.Timestamp(as_of) + pd.Timedelta(days=1)
    known = dates[dates < min(limit, end)]
    if not len(known):
        raise Insufficient("비교 시점 이전 수정종가 없음")
    return (str(t0.date()) if t0 is not None else None), str(known[-1].date())


def _reject(event, evidence, ticker, card):
    attrs = event.attrs
    if not event.verified:
        return "미검증"
    if event.announced_date < config.PRICE_START:
        return "가격 기준일 이전"
    if (event.announced_date >= evidence.day.isoformat()
            or event.event_id == card.get("event_id")
            or (event.source_url and event.source_url == card.get("url")
                and evidence.event_type == "export_control")):
        return "현재·미래 사건"
    if event.scope == "ticker" and event.ticker != ticker:
        return "다른 기업"
    if attrs.get(PRIMARY[event.event_type]) != evidence.primary:
        return "방향 불일치·미상"
    if event.event_type == "fomc":
        if attrs.get("size_bp") != evidence.size_bp:
            return "금리 변동 폭 불일치"
    elif event.event_type == "earnings":
        if (event.ticker != ticker or surprise_class(attrs.get("surprise_pct")) != evidence.primary
                or attrs.get("reported_eps") is None or attrs.get("estimated_eps") is None):
            return "동일 종목의 EPS 검증 불가"
    else:
        if ticker not in (attrs.get("affected_tickers") or []):
            return "규제 대상 종목 아님"
        if evidence.scope != attrs.get("scope"):
            return "규제 품목 불일치"
        if evidence.product and not re.search(rf"\b{re.escape(evidence.product)}\b", event.title, re.I):
            return "해당 제품 미확인"
    return ""


def _select(store, evidence, ticker, card):
    """유사도 상위 K개 제한 없이 L1의 종목·유형·방향 및 명시된 폭·품목을 강제한다."""
    chosen, excluded = [], []
    seen = set()
    events = store.events[store.events.event_type == evidence.event_type]
    for event in events.itertuples(index=False):
        reason = _reject(event, evidence, ticker, card)
        # 실적은 회계분기로, 나머지는 발표일로 묶어 같은 결정의 전재·정정을 제거한다.
        identity = event.attrs.get("fiscal_date") or event.announced_date
        if not reason and identity in seen:
            reason = "동일 사건 재보도"
        if reason:
            excluded.append(dict(announced_date=event.announced_date, title=event.title,
                                 event_id=event.event_id, ticker=event.ticker or ticker,
                                 direction=event.attrs.get(PRIMARY[event.event_type]), reason=reason))
        else:
            seen.add(identity)
            chosen.append(event)
    return chosen, excluded


def _period(row, record, k, prices, position, calculated):
    if position < 1 or position + k > len(prices):
        return "관측 미완료"
    end = position + k - 1
    row[f"end{k}"] = str(prices.index[end].date())
    if record is None:
        return "수익률 기록 없음"
    if record.t0 != row["t0"] or not row["aligned"]:
        return "거래일 불일치"
    if getattr(record, f"overlap{k}") != 0:
        return "다른 사건 중첩"
    block = prices.iloc[position - 1:end + 1]
    if not (block.gt(0) & block.lt(float("inf"))).all().all():
        return "결측·무효 가격"
    values = {}
    for prefix in ("raw", "mkt", "car"):
        key = f"{prefix}{k}"
        value = getattr(record, key)
        if value is None or not isfinite(value):
            return "수익률 결측"
        if not isclose(value, calculated[key], abs_tol=1e-8):
            return "가격 검산 불일치"
        values[key] = value * 100
    row.update(values)
    row[f"close{k}"] = float(block.iloc[-1, 0])
    return ""


def _details(store, events, ticker, cutoff):
    # 집단을 고른 뒤에만 수익률을 결합한다. 조회 종목의 가격과 같은 기간 SPY로 재검산한다.
    prices = store.wide.loc[:cutoff, [ticker, config.MARKET]]
    rets = daily_returns(prices)
    records = {r.event_id: r for r in store.returns[store.returns.ticker == ticker].itertuples()}
    rows = []
    for event in events:
        day = date.fromisoformat(event.announced_date)
        at = parse_time_et(event.announced_time_et)
        session = session_from_time(at, day) if at else event.session
        aligned, _ = align_t0(day, session, store.cal)
        pos = store.cal.position(event.t0)
        base = pos - 1
        has_base = 0 <= base < len(prices)
        value = prices.iloc[base, 0] if has_base else None
        row = dict(
            event_id=event.event_id, ticker=ticker, title=event.title,
            announced_date=event.announced_date, session=session, t0=event.t0,
            direction=event.attrs.get(PRIMARY[event.event_type]), source_url=event.source_url,
            base_date=str(prices.index[base].date()) if has_base else None,
            base_price=float(value) if value is not None and isfinite(value) and value > 0 else None,
            aligned=aligned is not None and str(aligned.date()) == event.t0,
        )
        calculated = window_stats(prices, rets, ticker, event.t0, store.cal)
        for k in config.HORIZONS:
            for key in ("end", "close", "raw", "car", "mkt"):
                row[f"{key}{k}"] = None
            row[f"reason{k}"] = _period(row, records.get(event.event_id), k, prices, pos, calculated)
        rows.append(row)
    return rows


def _summarize(rows, k):
    reasons = Counter(r[f"reason{k}"] for r in rows if r[f"reason{k}"])
    valid = [r for r in rows if not r[f"reason{k}"]]
    n = len(valid)
    stats = dict(n=n, excluded=dict(reasons), median=None, mkt=None, car=None, up=None, flat=None,
                 label=NO_SAMPLE if n == 0 else SMALL if n < config.MIN_SAMPLE else "")
    if n >= config.MIN_SAMPLE:
        raw = [r[f"raw{k}"] for r in valid]
        stats.update(median=median(raw), mkt=median(r[f"mkt{k}"] for r in valid),
                     car=median(r[f"car{k}"] for r in valid),
                     up=sum(p > 0 for p in raw), flat=sum(p == 0 for p in raw))
    return stats


def reaction_for(card: dict, ticker: str, *, as_of: datetime | date | None = None) -> dict:
    """백분율 단위(종목·SPY % 및 일별 초과수익률 합 %p). 표시 전에는 반올림하지 않는다."""
    ticker = ticker.upper().strip()
    report = dict(ticker=ticker, status="unknown", reason="", criterion="", cutoff=None, t0=None,
                  notes=[], rows=[], excluded=[], horizons={k: _summarize([], k) for k in config.HORIZONS})
    try:
        evidence = classify(card, ticker)
        report.update(criterion=evidence.criterion, event_type=evidence.event_type,
                      direction=evidence.primary, comparison_date=evidence.day.isoformat(),
                      proxy=evidence.is_proxy)
        store = _database()
        if ticker not in set(store.returns.ticker):
            raise Insufficient("해당 종목의 검증된 사건 이력 없음")
        notes = report["notes"]
        notes.append("동일 종목·사건·방향 전체 집계(L1) · 텍스트 유사도 하한 및 상위 건수 제한 없음")
        t0, cutoff = _boundaries(store, ticker, evidence, as_of or datetime.now(ET), notes)
        events, excluded = _select(store, evidence, ticker, card)
        rows = _details(store, events, ticker, cutoff)
        if any(row["session"] == "intraday" for row in rows):
            notes.append("과거 장중 발표의 일봉에는 발표 전 변동이 포함될 수 있음")
        if any(row["session"] == "unknown" for row in rows):
            notes.append("일부 과거 발표 시각 미상 · 해당일 또는 다음 개장일을 사용")
        horizons = {k: _summarize(rows, k) for k in config.HORIZONS}
        any_valid = any(h["n"] for h in horizons.values())
        report.update(status="ok" if any_valid else "empty", reason="" if any_valid else NO_SAMPLE,
                      t0=t0, cutoff=cutoff, rows=rows, excluded=excluded, horizons=horizons)
    except Insufficient as exc:
        report["reason"] = str(exc)
    except Exception:
        # 가격/DB 오류가 원문 뉴스 발송을 막거나 연결 정보가 로그에 남지 않게 한다.
        report.update(status="error", reason="과거 가격·사건 이력 조회 실패")
    return report


def reaction_text(report: dict, *, compact=False) -> str:
    """기본 경고 문구는 메시지 전체에 한 번만 붙이도록 발신자가 담당한다."""
    title = f"{report['ticker']} · {report['criterion'] or '과거 반응'}"
    if report["status"] != "ok":
        return f"{title} · {report['reason']}"
    lines = []
    for k in ([5] if compact else config.HORIZONS):
        h = report["horizons"][k]
        value = h["label"] or f"{h['median']:+.2f}%"
        lines.append(f"{k}일 {value}({h['n']}건)")
    summary = " · ".join(lines)
    five = report["horizons"][5]
    extra = ""
    if five["up"] is not None:
        extra = f" · 5일 상승 {five['up']}/{five['n']}건"
    if not compact and five["n"]:
        row = next(row for row in reversed(report["rows"]) if not row["reason5"])
        extra += f"\n최근 사례 {row['announced_date']} · 5일 {row['raw5']:+.2f}%"
    if not compact:
        scope = "동일 방향·폭" if report["event_type"] == "fomc" else "동일 조건"
        basis = " · 발행 시각 기준" if report["proxy"] else ""
        extra += f"\n{scope} 전체(L1 유사도 제한 해제) · {report['cutoff']}까지{basis}"
    return f"{title} · 거래일 중앙값\n{summary}{extra}"
