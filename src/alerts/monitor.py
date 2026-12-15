"""한 번 수집할 때의 처리. 캐시에는 재평가할 공개 피드와 전송 지문만 남긴다."""

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.alerts import ranking, sources, telegram
from src.alerts.settings import KST, Settings
from src.analysis.textsim import similarity

HOUR = 3600
# 전송은 최근 6시간, 밤사이 요약은 전날 21시부터. 발행 시각이 없는 기사는 쓰지 않는다.
PUBLIC_FIELDS = (
    "title",
    "summary",
    "provider",
    "source",
    "url",
    "publisher",
    "official",
    "published_at_utc",
    "package",
    "tag",
)


class History(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    started: int
    checked: int
    backup_checked: dict[str, int] = Field(default_factory=dict)
    day: str = ""
    ordinary: int = 0
    briefed: str = ""
    sent: dict[str, int] = Field(default_factory=dict)
    rows: list[dict] = Field(default_factory=list)

    @classmethod
    def restore(cls, path: Path, now: int):
        try:
            hist = cls.model_validate_json(path.read_bytes())
            if (
                0 < hist.started <= hist.checked <= now
                and now - hist.checked < 6 * HOUR
            ):
                return hist
        except (FileNotFoundError, ValidationError):
            pass
        # 최초 실행, 장기 중단, 캐시 소실 시 복구 시점 이후 기사만 허용한다.
        return cls(started=now, checked=now)

    def save(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(self.model_dump_json(), encoding="utf-8")
        temp.replace(path)


def clean_url(url):
    parts = urlsplit(url)
    params = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith(("utm_", "mc_"))
        and k.lower() not in {"fbclid", "gclid", "msclkid", "igshid", "ref_src"}
    ]
    return urlunsplit(
        (parts.scheme, parts.netloc.lower(), parts.path, urlencode(params), "")
    )


def published(item):
    return datetime.fromisoformat(item["published_at_utc"]).timestamp()


def public_rows(rows, now, started):
    unique = {}
    for row in rows:
        if not isinstance(row, dict) or not sources.is_live(row):
            continue
        item = {k: row[k] for k in PUBLIC_FIELDS if k in row}
        item["url"] = clean_url(item["url"])
        if not sources.is_live(item):
            continue
        if max(now - 12 * HOUR, started) < published(item) <= now:
            unique[item["url"].rstrip("/")] = item
    return sorted(unique.values(), key=published, reverse=True)[:1500]


def _title(card):
    return " ".join(re.findall(r"\w+|!=|[<>=~]+", card["title"].casefold()))


def _same(a, b):
    if a["event"] and b["event"]:
        return a["event"] == b["event"]
    # 유사한 제목이라도 버전·방향·후속 발표가 바뀌면 별건으로 본다.
    left, right = _title(a), _title(b)
    guard = r"\d+|[<>=!~]+|강화|완화|인하|인상|후속|정정|추가 발표|revis|correct|follow up|tighten|eas|cut|rais"
    return (
        re.findall(guard, left) == re.findall(guard, right)
        and similarity(left, right) >= 0.86
    )


def _keys(group):
    for card in group:
        for text in (card["url"].rstrip("/"), _title(card), card["event"]):
            if text:
                yield hashlib.sha256(text.encode()).hexdigest()


def ranked(rows, settings, inv, now):
    groups = []
    for item in rows:
        card = ranking.assess(item, settings, inv, now)
        if not card:
            continue
        for group in groups:
            if _same(group[0], card):
                group.append(card)
                break
        else:
            groups.append([card])

    result = []
    for group in groups:
        best = max(group, key=lambda c: (c["score"], published(c)))
        # 같은 문구의 전재나 동일 기관의 여러 채널에는 가산하지 않는다.
        if any(
            c["publisher"] != best["publisher"] and _title(c) != _title(best)
            for c in group
        ):
            best = ranking.assess(best, settings, inv, now, corroborated=True)
        result.append((best, set(_keys(group))))
    return sorted(
        result, key=lambda pair: (pair[0]["score"], published(pair[0])), reverse=True
    )


@dataclass
class Report:
    cold: bool
    related: int
    eligible: int = 0
    sent: int = 0
    digest_sent: bool = False
    failed: bool = False


def process(
    rows,
    settings: Settings,
    hist: History,
    now: datetime,
    deliver=None,
    *,
    private=False,
):
    """deliver가 없으면 수집 결과만 평가한다. 성공 응답을 받은 건만 전송 내역에 추가한다."""
    local = now.astimezone(KST)
    stamp = int(now.timestamp())
    day = local.date().isoformat()
    cold = hist.started == stamp
    if hist.day != day:
        hist.day, hist.ordinary = day, 0
    hist.checked = stamp
    hist.sent = {k: t for k, t in hist.sent.items() if stamp - t < 24 * HOUR}
    hist.rows = public_rows([*hist.rows, *rows], stamp, hist.started if deliver else 0)
    inv = ranking.inventory()
    cards = ranked(hist.rows, settings, inv, now)
    report = Report(cold, len(cards))
    ordinary = hist.ordinary
    for card, keys in cards:
        if stamp - published(card) > 6 * HOUR or keys.intersection(hist.sent):
            continue
        if not settings.allows(card["score"], now, ordinary):
            continue
        report.eligible += 1
        if deliver:
            if cold:
                break
            if not deliver(telegram.alert(card, settings, private=private)):
                report.failed = True
                return report
            hist.sent.update(dict.fromkeys(keys, stamp))
            report.sent += 1
            hist.ordinary += int(card["score"] < 90)
        ordinary += int(card["score"] < 90)
        if report.eligible == 3:
            break

    if deliver and settings.morning and local.hour == 8 and hist.briefed != day:
        end = local.replace(minute=0, second=0, microsecond=0)
        start = end - timedelta(hours=11)
        if hist.started < end.timestamp():
            overnight = [
                r
                for r in hist.rows
                if start.timestamp() <= published(r) < end.timestamp()
            ]
            related = ranked(overnight, settings, inv, now)
            threshold = max(settings.minimum, 90 if settings.urgent_only else 0)
            top = [c for c, _ in related if c["score"] >= threshold][:5]
            if deliver(
                telegram.digest(
                    top,
                    len(overnight),
                    len(related),
                    now,
                    settings,
                    private=private,
                    partial=hist.started > start.timestamp(),
                )
            ):
                hist.briefed = day
                report.digest_sent = True
            else:
                report.failed = True
    return report
