"""SQLite 접근 도우미. 테이블 정의는 여기 한 곳에만 둔다."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

import pandas as pd

import config

_DB_OVERRIDE: Path | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS prices (
    ticker TEXT, date TEXT, adj_close REAL, close REAL, volume REAL,
    PRIMARY KEY (ticker, date)
);
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    event_type TEXT,          -- earnings | fomc | export_control
    scope TEXT,               -- ticker | market
    ticker TEXT,              -- scope=ticker 일 때만
    announced_date TEXT,      -- 미국 동부 기준 발표일
    announced_time_et TEXT,   -- HH:MM, 모르면 ''
    session TEXT,             -- pre | intraday | post | unknown
    time_known INTEGER,
    t0 TEXT,
    attrs_json TEXT,
    title TEXT,
    description TEXT,
    source_name TEXT,
    source_url TEXT,
    verified INTEGER
);
CREATE TABLE IF NOT EXISTS event_returns (
    event_id TEXT, ticker TEXT, t0 TEXT,
    car1 REAL, car5 REAL, car20 REAL,
    raw1 REAL, raw5 REAL, raw20 REAL,
    mkt1 REAL, mkt5 REAL, mkt20 REAL,
    pre5 REAL,
    overlap1 INTEGER, overlap5 INTEGER, overlap20 INTEGER,
    path_json TEXT,
    PRIMARY KEY (event_id, ticker)
);
CREATE TABLE IF NOT EXISTS news (
    news_id TEXT PRIMARY KEY, published_at_utc TEXT, source TEXT, title TEXT,
    url TEXT, summary TEXT, tickers TEXT, provider TEXT, dedup_group TEXT
);
CREATE TABLE IF NOT EXISTS llm_cache (
    key TEXT PRIMARY KEY, provider TEXT, model TEXT, task TEXT,
    prompt TEXT, response TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY, created_at TEXT, mode TEXT, scenario TEXT,
    state_json TEXT
);
CREATE TABLE IF NOT EXISTS forecasts (
    run_id TEXT PRIMARY KEY, created_at TEXT, ticker TEXT, event_type TEXT,
    query_t0 TEXT, lean TEXT, confidence TEXT, horizon_days INTEGER,
    base_date TEXT, base_close REAL, base_spy REAL, payload_json TEXT
);
"""


def set_db_path(path: str | Path | None) -> None:
    """테스트 등에서 DB 파일을 바꿀 때 사용."""
    global _DB_OVERRIDE
    _DB_OVERRIDE = Path(path) if path else None


def db_path() -> Path:
    return _DB_OVERRIDE or config.DB_PATH


@contextmanager
def connect():
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init_db() -> None:
    with connect() as con:
        con.executescript(SCHEMA)


def db_exists() -> bool:
    return db_path().exists()


def read_df(sql: str, params: tuple | list = ()) -> pd.DataFrame:
    with connect() as con:
        return pd.read_sql_query(sql, con, params=params)


def replace_table(df: pd.DataFrame, table: str) -> None:
    """테이블 내용을 df로 통째로 교체(스키마는 유지)."""
    init_db()
    with connect() as con:
        con.execute(f"DELETE FROM {table}")
        if len(df):
            df.to_sql(table, con, if_exists="append", index=False)


def execute(sql: str, params: tuple | list = ()) -> None:
    with connect() as con:
        con.execute(sql, params)


def query_one(sql: str, params: tuple | list = ()):
    with connect() as con:
        cur = con.execute(sql, params)
        return cur.fetchone()


def set_meta(key: str, value) -> None:
    init_db()
    execute(
        "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
        (key, json.dumps(value, ensure_ascii=False)),
    )


def get_meta(key: str, default=None):
    if not db_exists():
        return default
    try:
        row = query_one("SELECT value FROM meta WHERE key = ?", (key,))
    except sqlite3.OperationalError:
        return default
    return json.loads(row[0]) if row else default


def use_app_copy():
    """기준 DB가 바뀌면 새 로컬 작업 DB를 만든다. 오프라인·테스트 DB는 그대로 사용한다."""
    if config.OFFLINE_DEMO or config.IS_SYNTHETIC or db_path()!=config.ROOT/"data"/"market_lens.db":
        return
    import hashlib
    import os
    import tempfile
    source=db_path()
    directory=config.DATA_DIR/".local"
    directory.mkdir(exist_ok=True,mode=0o700)
    with source.open("rb") as fp:
        digest=hashlib.file_digest(fp,"sha256").hexdigest()[:16]
    dest=directory/f"market-{digest}.db"
    if not dest.exists():
        with tempfile.NamedTemporaryFile(dir=directory,delete=False) as tmp:
            tmp.write(source.read_bytes())
        os.replace(tmp.name,dest)
    set_db_path(dest)
