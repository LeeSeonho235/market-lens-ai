"""Actions 전용 설정. Streamlit의 로컬 프로필이나 업로드는 읽지 않는다."""

from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

import config

KST = ZoneInfo("Asia/Seoul")
Term = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
]
Terms = Annotated[tuple[Term, ...], Field(max_length=50)]
Hour = Annotated[int, Field(ge=0, le=23)]


class Settings(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True, hide_input_in_errors=True
    )

    # 기존 tickers는 관심 목록이다. 보유 종목은 공개 캐시나 로그에 쓰지 않는다.
    tickers: Terms = tuple(config.TICKERS)
    holdings: tuple[
        Annotated[
            str,
            StringConstraints(
                strip_whitespace=True,
                to_upper=True,
                pattern=r"^[A-Za-z]{1,6}([.-][A-Za-z]{1,2})?$",
            ),
        ],
        ...,
    ] = Field(default=(), max_length=50)

    @property
    def tracked(self) -> tuple[str, ...]:
        return tuple(sorted({t.upper() for t in (*self.tickers, *self.holdings)}))

    keywords: Terms = (
        "Gemini",
        "OpenAI",
        "Python",
        "Pandas",
        "Streamlit",
        "LangGraph",
        "AI Agent",
        "머신러닝",
        "반도체",
        "금리",
        "환율",
    )
    exclude: Terms = ()
    minimum: int = Field(default=80, ge=0, le=100)
    urgent_only: bool = False
    daily_limit: int = Field(default=10, ge=0, le=100)
    quiet_start: Hour = 23
    quiet_end: Hour = 7
    morning: bool = False

    def allows(self, score: int, now: datetime, ordinary: int) -> bool:
        hour = now.astimezone(KST).hour
        quiet = (hour - self.quiet_start) % 24 < (
            self.quiet_end - self.quiet_start
        ) % 24
        if score < self.minimum:
            return False
        return score >= 90 or (
            not quiet and not self.urgent_only and ordinary < self.daily_limit
        )
