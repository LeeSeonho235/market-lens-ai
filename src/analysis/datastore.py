"""분석에 필요한 데이터를 한 번 읽어 메모리에 둔다(에이전트·화면·백테스트 공용)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache

import pandas as pd

import config
from src import db
from src.data.calendar import TradingCalendar
from src.data.prices import load_prices_long, to_wide


@dataclass
class Store:
    events: pd.DataFrame          # events 테이블 + attrs(dict)
    returns: pd.DataFrame         # event_returns 테이블
    wide: pd.DataFrame            # 수정종가 (date x ticker)
    cal: TradingCalendar
    context: pd.DataFrame         # FRED 시장 환경(DFF, DGS10, VIXCLS)

    def event(self, event_id: str) -> pd.Series | None:
        m = self.events[self.events["event_id"] == event_id]
        return m.iloc[0] if len(m) else None

    def rows_for(self, event_id: str) -> pd.DataFrame:
        return self.returns[self.returns["event_id"] == event_id]


def _load_context() -> pd.DataFrame:
    try:
        df = db.read_df("SELECT value FROM meta WHERE key='context_json'")
        if len(df):
            obj = json.loads(json.loads(df.iloc[0, 0]))
            ctx = pd.DataFrame(obj["data"], index=pd.to_datetime(obj["index"]), columns=obj["columns"])
            return ctx.sort_index()
    except Exception:
        pass
    return pd.DataFrame()


@lru_cache(maxsize=1)
def get_store() -> Store:
    if not db.db_exists():
        raise FileNotFoundError(f"{db.db_path()} 가 없습니다. `python scripts/build_all.py` 를 먼저 실행하세요.")
    events = db.read_df("SELECT * FROM events")
    if events.empty:
        raise RuntimeError("events 테이블이 비어 있습니다. `python scripts/build_all.py` 를 실행하세요.")
    events["attrs"] = events["attrs_json"].map(lambda s: json.loads(s) if s else {})
    events["ticker"] = events["ticker"].fillna("")
    returns = db.read_df("SELECT * FROM event_returns")
    wide = to_wide(load_prices_long())
    cal = TradingCalendar(wide[config.MARKET].dropna().index)
    return Store(events=events, returns=returns, wide=wide, cal=cal, context=_load_context())


def reset_store() -> None:
    get_store.cache_clear()


def save_context(ctx: pd.DataFrame) -> None:
    if ctx is None or ctx.empty:
        return
    payload = {"index": [d.strftime("%Y-%m-%d") for d in ctx.index],
               "columns": list(ctx.columns),
               "data": ctx.where(pd.notna(ctx), None).values.tolist()}
    db.set_meta("context_json", json.dumps(payload))
