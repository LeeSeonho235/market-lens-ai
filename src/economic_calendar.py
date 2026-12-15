"""US economic release calendar. Offline snapshot and optional BLS-only refresh.

Scores are editorial priorities, not probabilities or forecasts of price changes.
US dates are publication dates, not the start of the meeting or survey month.
"""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from http.client import HTTPException
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
EASTERN = ZoneInfo("America/New_York")
SNAPSHOT = "2026-12-16"
BLS_ICS = "https://www.bls.gov/schedule/news_release/bls.ics"
FED = "https://www.federalreserve.gov"
BEA = "https://www.bea.gov/news/schedule"


@dataclass(frozen=True)
class Event:
    key: str
    starts_at: datetime
    title: str
    category: str
    score: int
    reason: str
    url: str
    source: str
    note: str
    estimated: bool = False

    @property
    def day(self) -> date:
        return self.starts_at.date()

    @property
    def time_label(self) -> str:
        return self.starts_at.strftime("%H:%M") + (" 예상" if self.estimated else "")


def _kst(iso_day: str, hour: int = 8, minute: int = 30) -> datetime:
    return (
        datetime.fromisoformat(iso_day)
        .replace(hour=hour, minute=minute, tzinfo=EASTERN)
        .astimezone(KST)
    )


# Official statement dates and revised 2027 calendar, US Eastern time.
# https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm
# 2027-10-26/27 is a strategy meeting without a rate announcement.
_FOMC = {
    2026: ("01-28", "03-18", "04-29", "06-17", "07-29", "09-16", "10-28", "12-09"),
    2027: ("01-27", "03-17", "04-28", "06-09", "07-28", "09-15", "11-17"),
}


def _other_events():
    for year, days in _FOMC.items():
        for day in days:
            local = f"{year}-{day}"
            estimated = year == 2027
            if estimated:
                url = FED + "/newsevents/pressreleases/monetary20261112a.htm"
                note = f"미 동부 {local} 결정 예정. 시각은 이전 발표의 14시 기준 추정이며 변경될 수 있습니다."
            else:
                url = (
                    FED
                    + "/newsevents/pressreleases/monetary"
                    + local.replace("-", "")
                    + "a.htm"
                )
                note = f"미 동부 {local} 14시 발표. 한국은 다음 날 새벽입니다."
            yield Event(
                f"fomc-{local}",
                _kst(local, 14, 0),
                "FOMC 기준금리 결정",
                "통화정책",
                90,
                "미국 정책금리와 향후 금리 경로는 기업의 자금 조달 비용과 주식 평가에 영향을 줍니다.",
                url,
                "연준",
                note,
                estimated,
            )
    yield Event(
        "minutes-2026-12",
        _kst("2026-12-30", 14, 0),
        "FOMC 의사록 공개",
        "통화정책",
        76,
        "위원들의 물가·고용 판단에서 향후 정책 방향에 대한 단서를 확인할 수 있습니다.",
        FED + "/newsevents/2026-december.htm",
        "연준",
        "12월 8~9일 회의 기록 공개 예정.",
    )
    yield Event(
        "gdp-2026-q3-third",
        _kst("2026-12-23"),
        "미국 GDP 3차 추정치",
        "성장",
        72,
        "경기와 기업 매출 전망을 점검합니다. 앞선 두 차례 추정치 대비 수정 폭이 중요합니다.",
        BEA,
        "BEA",
        "2026년 3분기 국내총생산과 기업 이익.",
    )
    yield Event(
        "pce-2026-11",
        _kst("2026-12-23"),
        "미국 개인소비지출(PCE) 물가",
        "물가",
        86,
        "연준이 주목하는 물가 지표입니다. 소비 증가율과 함께 금리 전망에 영향을 줄 수 있습니다.",
        BEA,
        "BEA",
        "2026년 11월 개인소득·지출 발표에 포함.",
    )


# (official ICS summary prefix, label, category, priority, rationale)
_SERIES = {
    "cpi": (
        "Consumer Price Index",
        "미국 소비자물가(CPI)",
        "물가",
        88,
        "소비자물가가 예상과 다르면 시장의 금리 전망과 기업 가치 평가가 달라질 수 있습니다.",
    ),
    "jobs": (
        "Employment Situation",
        "미국 고용보고서",
        "고용",
        85,
        "비농업 고용, 실업률, 임금 증가율은 소비 여력과 금리 전망에 영향을 줍니다.",
    ),
    "ppi": (
        "Producer Price Index",
        "미국 생산자물가(PPI)",
        "물가",
        74,
        "생산자 판매가격 변화를 통해 공급망의 비용 압력을 살펴볼 수 있습니다.",
    ),
    "trade": (
        "U.S. Import and Export Price Indexes",
        "미국 수출입물가지수",
        "물가",
        61,
        "수입 원가와 수출 가격 변화를 확인할 수 있어 해외 조달 비중이 높은 기업에 관련됩니다.",
    ),
    "jolts": (
        "Job Openings and Labor Turnover Survey",
        "미국 구인·이직 보고서(JOLTS)",
        "고용",
        70,
        "구인 건수와 자발적 퇴사율은 고용 수요와 임금 압력의 변화를 보여줍니다.",
    ),
}

# https://www.bls.gov/schedule/2026/home.htm and /2027/home.htm
# First reference month + successive publication dates (MMDD). A release
# may be delayed across months, so do not derive its identity from the date.
_DATES = {
    2026: {
        "cpi": (
            "2025-12",
            "0113 0213 0311 0410 0512 0610 0714 0812 0911 1014 1110 1210",
        ),
        "jobs": (
            "2025-12",
            "0109 0211 0306 0403 0508 0605 0702 0807 0904 1002 1106 1204",
        ),
        "ppi": (
            "2025-11",
            "0114 0130 0227 0318 0414 0513 0611 0715 0813 0910 1015 1113 1215",
        ),
        "trade": (
            "2025-11",
            "0115 0210 0305 0325 0415 0514 0616 0717 0818 0916 1016 1117 1217",
        ),
        "jolts": (
            "2025-11",
            "0107 0205 0313 0331 0505 0602 0630 0804 0901 0929 1103 1201",
        ),
    },
    2027: {
        "cpi": (
            "2026-12",
            "0113 0211 0310 0413 0512 0610 0714 0811 0914 1014 1110 1210",
        ),
        "jobs": (
            "2026-12",
            "0108 0205 0305 0402 0507 0604 0702 0806 0903 1008 1105 1203",
        ),
        "ppi": (
            "2026-12",
            "0114 0212 0312 0414 0513 0611 0715 0810 0910 1015 1112 1215",
        ),
        "trade": (
            "2026-12",
            "0115 0217 0317 0416 0514 0616 0716 0813 0917 1019 1116 1216",
        ),
        "jolts": (
            "2026-11",
            "0105 0202 0309 0330 0504 0602 0629 0803 0831 1005 1102 1201",
        ),
    },
}


def _bls_event(kind, year, month, at, *, online=False):
    _, label, category, score, reason = _SERIES[kind]
    source = f"https://www.bls.gov/schedule/{at.astimezone(EASTERN).year}/home.htm"
    return Event(
        f"{kind}-{year}-{month:02d}",
        at.astimezone(KST),
        label,
        category,
        score,
        reason,
        source,
        "BLS",
        f"{year}년 {month}월 기준. "
        + ("BLS 온라인 일정 반영." if online else "미국 노동통계국 발표 일정."),
    )


def _snapshot():
    yield from _other_events()
    for year, sets in _DATES.items():
        for kind, (first, entries) in sets.items():
            y, m = map(int, first.split("-"))
            for offset, mmdd in enumerate(entries.split()):
                ry, rm = divmod(y * 12 + m - 1 + offset, 12)
                hour, minute = (10, 0) if kind == "jolts" else (8, 30)
                at = _kst(f"{year}-{mmdd[:2]}-{mmdd[2:]}", hour, minute)
                yield _bls_event(kind, ry, rm + 1, at)


_MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]


def _parse_ics(data: str):
    """Read only recognized monthly, timed BLS releases; ignore unrelated fields."""
    unfolded = re.sub(r"\r?\n[ \t]", "", data).replace("\r\n", "\n")
    if "BEGIN:VCALENDAR" not in unfolded or "END:VCALENDAR" not in unfolded:
        raise ValueError("missing calendar")
    for block in re.findall(r"BEGIN:VEVENT\n(.*?)\nEND:VEVENT", unfolded, re.DOTALL):
        line = re.search(r"^SUMMARY(?:;[^:\n]+)?:(.*)$", block, re.MULTILINE)
        if not line:
            continue
        summary = line[1].strip()
        for kind, details in _SERIES.items():
            stamp = re.fullmatch(
                re.escape(details[0]) + r" for ([a-zA-Z]+) (\d{4})",
                summary,
                re.IGNORECASE,
            )
            if stamp:
                break
        if not stamp or stamp[1].title() not in _MONTHS:
            continue
        year, month = int(stamp[2]), _MONTHS.index(stamp[1].title()) + 1
        if "STATUS:CANCELLED" in block:
            yield f"{kind}-{year}-{month:02d}", None
            continue
        dt = re.search(
            r"^DTSTART((?:;[^:\n]+)?):(\d{8}T\d{6})(Z?)$", block, re.MULTILINE
        )
        if not dt:
            continue
        zone = re.search('TZID="?([^";]+)', dt[1])
        if zone and zone[1] not in {
            "America/New_York",
            "US/Eastern",
            "US-Eastern",
            "Eastern Standard Time",
        }:
            continue
        at = datetime.strptime(dt[2], "%Y%m%dT%H%M%S").replace(
            tzinfo=UTC if dt[3] else EASTERN
        )
        event = _bls_event(kind, year, month, at, online=True)
        yield event.key, event


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _download_ics():
    req = Request(BLS_ICS, headers={"User-Agent": "MarketLensAI/2.3 economic calendar"})
    with build_opener(_NoRedirect).open(req, timeout=5) as response:
        if response.geturl() != BLS_ICS:
            raise ValueError("unexpected calendar URL")
        raw = response.read(1_000_001)
        if len(raw) > 1_000_000:
            raise ValueError("calendar size")
    return raw.decode("utf-8-sig")


def load_events(refresh: bool = False) -> tuple[list[Event], str]:
    by_id = {item.key: item for item in _snapshot()}
    status = f"공식 일정 기준일 {SNAPSHOT} · 내장 일정"
    if refresh:
        try:
            patch = dict(_parse_ics(_download_ics()))
            if not patch:
                raise ValueError("no supported events")
        except (OSError, ValueError, EOFError, HTTPException, OverflowError):
            status = f"BLS 갱신 실패 · {SNAPSHOT} 기준 내장 일정 유지"
        else:
            for key, item in patch.items():
                if item is None:
                    by_id.pop(key, None)
                else:
                    by_id[key] = item
            status = f"BLS 온라인 일정 {len(patch)}건 반영 · 그 외 {SNAPSHOT} 기준"
    return sorted(by_id.values(), key=lambda e: (e.starts_at, -e.score, e.key)), status


def events(refresh: bool = False) -> list[Event]:
    return load_events(refresh)[0]
