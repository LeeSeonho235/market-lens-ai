"""같은 조건 집계용 보수적 분류. 중요도 점수와 사용자 관심사는 판정에 쓰지 않는다."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from fractions import Fraction
import re

import config
from src.analysis.fed_statement import statement_date
from src.data.calendar import ET, to_et
from src.data.events_builder import surprise_class

_UNCERTAIN = re.compile(
    r"\b(?:rumou?rs?|preview|forecast|plans?|would|may|could|might|will|likely|"
    r"unlikely|proposes?|proposal|minutes|explained|commentary|analysis|predicts?|"
    r"expects?|expected to|(?<!decided )to (?:cut|hike|hold|report|announce)|if|not|denies)\b"
    r"|의사록|해설|전망|예정|예상되|예측|관측|미확정|논의|검토|가능성|부인|취소|않았|시사|[?]",
    re.I,
)
_FED = re.compile(r"\b(?:FOMC|Fed|Federal Reserve)\b|미국 연방준비제도|연준", re.I)
_FED_MOVES = {
    "cut": (r"cuts?|lower(?:ed|s)?|reduc(?:e|ed|es)", "인하"),
    "hike": (r"raises?|raised|hikes?|hiked|increas(?:e|ed|es)", "인상"),
    "hold": (r"holds?|held|keeps?|kept|maintains?", "동결"),
}
_FED_SIZE = re.compile(
    r"(?<![\d./])(?:(\d{1,3})\s*(?:bp[s]?\b|basis points?\b|bp(?=[가-힣]))|"
    r"(\d(?:\.\d{1,2}|/[24])?)\s*(?:%p|%포인트|퍼센트포인트|percentage points?))", re.I
)


class Insufficient(ValueError):
    """기사 근거로 비교 대상을 확정할 수 없다."""


@dataclass(frozen=True)
class Evidence:
    event_type: str
    primary: str
    criterion: str
    day: date
    instant: datetime | None
    is_proxy: bool
    size_bp: int | None = None
    scope: str = ""
    product: str = ""


def _timing(card):
    # 시각 없는 기사에 임의의 00시나 장중 시간을 붙이지 않는다.
    value = card.get("announced_at_utc") or card.get("published_at_utc") or card.get("published_at")
    proxy = not card.get("announced_at_utc")
    official_day = statement_date(card.get("url"))
    try:
        dt = datetime.fromisoformat(str(value))
        instant = to_et(dt) if dt.tzinfo else None
        day = instant.date() if instant else dt.date()
    except ValueError:
        if official_day and not value:
            return official_day, None, False
        raise Insufficient("발표일·발행일을 확인할 수 없음") from None
    if official_day:
        if not proxy and day != official_day:
            raise Insufficient("성명 날짜와 발표 시각 불일치")
        return official_day, instant if day == official_day else None, proxy and day == official_day
    return day, instant, proxy


def fed_move(text, *, allow_missing_size=False):
    """전재 판정만 폭 미상을 허용한다. 수익률 계산의 기준은 완화하지 않는다."""
    actions = set()
    for action, (verb, label) in _FED_MOVES.items():
        if re.search(
            rf"\b(?:{verb}) (?:the )?(?:(?:interest|key|policy|federal funds|target) )?rates?\b"
            rf"|\b(?:{verb}) (?:the )?target range for the federal funds rate\b"
            rf"|(?:기준)?금리(?:를)?\s*(?:[\d./]+\s*(?:bp[s]?|%p|%포인트|퍼센트포인트)\s*)?{label}"
            rf"|[\d./]+\s*(?:bp[s]?|%p|%포인트)\s*{label}", text, re.I,
        ):
            actions.add(action)
    if len(actions) != 1:
        raise Insufficient("금리 결정 방향이 없거나 상충함")
    action = actions.pop()
    sizes = {
        Fraction(bp) if bp else Fraction(point) * 100
        for bp, point in _FED_SIZE.findall(text)
    }
    if action == "hold":
        sizes.add(0)
    if not sizes and allow_missing_size:
        return action, None
    if len(sizes) != 1 or (size := sizes.pop()) % 1 or (not size and action != "hold"):
        raise Insufficient("금리 변동 폭이 없거나 상충함")
    return action, int(size)


def _fed(text, timing):
    action, size = fed_move(text)
    label = _FED_MOVES[action][1]
    return Evidence("fomc", action, f"FOMC {int(size)}bp {label}", *timing, size_bp=int(size))


def _mentions(text, aliases):
    return any(re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", text, re.I) for name in aliases)


def _earnings(text, ticker, timing):
    named = [t for t, names in config.TICKER_ALIASES.items() if _mentions(text, names[:3])]
    if named != [ticker]:
        raise Insufficient("동일 기업의 실적 발표인지 확인 필요")
    # DB의 ±2% 경계를 동일하게 사용한다. 매출만 상회했거나 방향만 있는 기사는 보류.
    percentages = re.findall(
        r"(?:EPS|주당순이익)\s*(?:surprise|서프라이즈|예상(?:치)?\s*대비)\s*[:：]?\s*"
        r"([+-]?\d+(?:\.\d+)?)\s*%\s*(상회|하회|부합)?", text, re.I,
    )
    classes = set()
    for number, word in percentages:
        if (number.startswith("+") and word == "하회") or (number.startswith("-") and word == "상회"):
            raise Insufficient("EPS 수치와 방향이 상충함")
        pct = -abs(float(number)) if word == "하회" else float(number)
        if word == "부합" and surprise_class(pct) != "inline":
            raise Insufficient("EPS 수치와 분류가 상충함")
        classes.add(surprise_class(pct))
    if len(classes) != 1:
        raise Insufficient("실제 EPS의 예상 대비 수치 확인 필요")
    primary = classes.pop()
    label = {"beat": "상회", "miss": "하회", "inline": "부합"}[primary]
    return Evidence("earnings", primary, f"실적 EPS {label} (±2% 기준)", *timing)


def _export(text, ticker, timing):
    if not re.search(r"\bBIS\b|\bUS\b|U\.S\.|미국|Commerce", text, re.I):
        raise Insufficient("미국 수출 규제인지 확인 필요")
    targets = [t for t, terms in config.TICKER_ALIASES.items() if _mentions(text, terms)]
    if targets != [ticker]:
        raise Insufficient("규제 적용 종목 불명확")
    scopes = {
        "remote_access": ("원격 접근", r"remote.access|원격\s*(?:접속|접근)"),
        "equipment": ("제조장비", r"manufacturing equipment|제조\s*장비"),
        "chips": ("칩", r"chips?|semiconductors?|GPU|AI\s*칩|반도체|H200|H20|MI325X"),
    }
    scope = next((key for key, (_, rx) in scopes.items() if re.search(rx, text, re.I)), None)
    if not scope:
        raise Insufficient("규제 대상 품목 확인 필요")
    models = set(re.findall(r"\b(?:H20|H200|H100|A100|MI308|MI325X|MI350)\b", text.upper()))
    if len(models) > 1:
        raise Insufficient("제품별 적용 범위 확인 필요")
    product = next(iter(models), "")
    tight = re.search(r"tighten(?:s|ed)?|restricts|impos(?:es|ed)|강화|허가\s*의무화", text, re.I)
    ease = re.search(r"\b(?:eas(?:e|es|ed)|lifts?|relaxes)\b|완화|해제", text, re.I)
    if bool(tight) == bool(ease):
        raise Insufficient("수출 규제 방향 확인 필요")
    action, label = ("tighten", "강화") if tight else ("ease", "완화")
    return Evidence("export_control", action, f"{product or scopes[scope][0]} 수출 규제 {label}",
                    *timing, scope=scope, product=product)


def classify(card: dict, ticker: str) -> Evidence:
    title = str(card.get("title") or "")[:400]
    text = " ".join((title + " " + str(card.get("summary") or "")[:500]).split())
    if not title.strip() or _UNCERTAIN.search(text):
        raise Insufficient("전망·해설 또는 미확인 발표")
    if _FED.search(title):
        return _fed(text, _timing(card))
    if re.search(r"earnings|financial results|EPS|실적|주당순이익", title, re.I):
        return _earnings(text, ticker, _timing(card))
    if re.search(r"export[ -](?:control|restriction|license|ban)|수출\s*(?:규제|통제)", text, re.I):
        return _export(text, ticker, _timing(card))
    raise Insufficient("비교 가능한 유형은 실적·FOMC·반도체 수출 규제")
