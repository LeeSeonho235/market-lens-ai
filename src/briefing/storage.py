"""단일 사용자용 로컬 저장소. 금융 DB·수집 원본과 분리한다."""

import json
import sqlite3
from contextlib import contextmanager

from pydantic import BaseModel, ConfigDict, Field

import config
from src.briefing.sectors import CLOUD, ROBOT, SECTORS


class Profile(BaseModel):
    # 이전 프로필의 폐기된 키는 읽을 때 무시한다. 저장 전까지 원본은 바꾸지 않는다.
    model_config = ConfigDict(extra="ignore")

    companies: list[str] = Field(default_factory=list)
    tickers: list[str] = Field(default_factory=list)
    sectors: list[str] = Field(default_factory=list)


SAMPLE = Profile(
    companies=["NVIDIA", "Tesla", "Microsoft"],
    tickers=["NVDA", "TSLA", "MSFT"],
    sectors=["반도체", "AI·클라우드", "전기차·배터리"],
)
_SECTOR_NAMES = {part.casefold(): name for name in SECTORS for part in name.split("·")}
_SECTOR_NAMES.update({"스마트팩토리": ROBOT, "인공지능": CLOUD})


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
                CREATE TABLE IF NOT EXISTS web_polls(provider TEXT, sampled INTEGER,
                    PRIMARY KEY(provider, sampled));
            """)
            yield con
    finally:
        con.close()


def load_profile():
    with local_db() as con:
        row = con.execute("SELECT value FROM profile WHERE id=1").fetchone()
    if not row:
        return SAMPLE.model_copy(deep=True)
    profile = Profile.model_validate_json(row[0])
    profile.sectors = list(dict.fromkeys(
        _SECTOR_NAMES.get(label.strip().casefold(), label) for label in profile.sectors
    ))
    return profile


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
            update = con.execute(
                """UPDATE feeds SET status=?, succeeded=?, items=?
                WHERE provider=? AND attempted=?""",
                (status, attempted, json.dumps(items, ensure_ascii=False), provider, attempted),
            )
        else:
            update = con.execute(
                "UPDATE feeds SET status=? WHERE provider=? AND attempted=?", (status, provider, attempted)
            )
        # 정상 빈 응답([])도 관측이다. 오류(None)와 뒤늦게 끝난 이전 요청은 제외한다.
        if items is not None and update.rowcount:
            con.execute("INSERT OR IGNORE INTO web_polls VALUES(?,?)", (provider, attempted))
            con.execute("DELETE FROM web_polls WHERE sampled <= ?", (attempted - 7200,))


def recent_polls(now):
    """기사의 발행 시각만으로 이전 구간을 관측한 것으로 간주하지 않는다."""
    with local_db() as con:
        return con.execute(
            "SELECT provider, sampled FROM web_polls WHERE sampled > ? AND sampled <= ?",
            (now - 7200, now),
        ).fetchall()


def feeds():
    with local_db() as con:
        records = con.execute(
            "SELECT provider, attempted, succeeded, status, items FROM feeds ORDER BY provider"
        )
        return {
            name: {"attempted": start, "succeeded": ok, "status": status, "items": json.loads(data)}
            for name, start, ok, status, data in records
        }
