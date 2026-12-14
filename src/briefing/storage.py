"""단일 사용자용 로컬 저장소. 금융 DB·수집 원본과 분리한다."""

import json
import sqlite3
from contextlib import contextmanager

from pydantic import BaseModel, Field

import config


class Profile(BaseModel):
    companies: list[str] = Field(default_factory=list)
    tickers: list[str] = Field(default_factory=list)
    sectors: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    projects: dict[str, list[str]] = Field(default_factory=dict)
    research: list[str] = Field(default_factory=list)
    careers: list[str] = Field(default_factory=list)


SAMPLE = Profile(
    companies=["NVIDIA", "Tesla", "Microsoft"],
    tickers=["NVDA", "TSLA", "MSFT"],
    sectors=["AI", "로봇", "스마트팩토리"],
    tools=["Gemini", "Python", "LangGraph", "Streamlit"],
    projects={
        "MARKET LENS AI": ["Gemini", "LangGraph", "Streamlit", "Python"],
        "FieldMemory AI": ["3DGS", "디지털 트윈"],
    },
    research=["3DGS", "디지털 트윈", "Computer Vision"],
    careers=["AI 엔지니어"],
)


@contextmanager
def local_db():
    directory = config.DATA_DIR / ".local"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    con = sqlite3.connect(directory / "briefing.sqlite3")
    try:
        with con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS profile(id INTEGER PRIMARY KEY, value TEXT);
                CREATE TABLE IF NOT EXISTS feedback(article TEXT PRIMARY KEY, state TEXT);
                CREATE TABLE IF NOT EXISTS feeds(provider TEXT PRIMARY KEY, attempted INTEGER,
                    succeeded INTEGER, status TEXT, items TEXT);
            """)
            yield con
    finally:
        con.close()


def load_profile():
    with local_db() as con:
        row = con.execute("SELECT value FROM profile WHERE id=1").fetchone()
    return Profile.model_validate_json(row[0]) if row else SAMPLE.model_copy(deep=True)


def save_profile(profile):
    with local_db() as con:
        con.execute("INSERT OR REPLACE INTO profile VALUES(1,?)", (profile.model_dump_json(),))


def mark(key, state):
    with local_db() as con:
        if state in ("read", "hidden"):
            con.execute("INSERT OR REPLACE INTO feedback VALUES (?,?)", (key, state))
        elif state is None:
            con.execute("DELETE FROM feedback WHERE article=?", (key,))
        else:
            raise ValueError("잘못된 피드백")


def feedback():
    with local_db() as con:
        return dict(con.execute("SELECT article, state FROM feedback"))


def reserve(provider, now, interval):
    """동시 세션에서도 네트워크 요청 전 짧은 트랜잭션으로 호출 간격을 확보한다."""
    with local_db() as con:
        cur = con.execute(
            """
            INSERT INTO feeds VALUES(?,?,NULL,'조회 중','[]')
            ON CONFLICT(provider) DO UPDATE SET attempted=excluded.attempted, status='조회 중'
            WHERE feeds.attempted <= excluded.attempted - ?
        """,
            (provider, now, interval),
        )
        return bool(cur.rowcount)


def finish(provider, attempted, status, items=None):
    with local_db() as con:
        if items:
            con.execute(
                """UPDATE feeds SET status=?, succeeded=?, items=?
                WHERE provider=? AND attempted=?""",
                (status, attempted, json.dumps(items, ensure_ascii=False), provider, attempted),
            )
        else:
            con.execute(
                "UPDATE feeds SET status=? WHERE provider=? AND attempted=?", (status, provider, attempted)
            )


def feeds():
    with local_db() as con:
        records = con.execute(
            "SELECT provider, attempted, succeeded, status, items FROM feeds ORDER BY provider"
        )
        return {
            name: {"attempted": start, "succeeded": ok, "status": status, "items": json.loads(data)}
            for name, start, ok, status, data in records
        }
