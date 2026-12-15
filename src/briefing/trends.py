"""웹에서 관측한 사건 수. 관심 목록, 점수, 가격 등락은 사용하지 않는다."""

from collections import defaultdict
from dataclasses import dataclass

from src.briefing import feeds, sectors
from src.data import news

HOUR = 3600


@dataclass(frozen=True)
class Trend:
    sector: str
    keys: tuple[str, ...]
    previous: int | None
    latest: int

    @property
    def count(self):
        return len(self.keys)

    @property
    def change(self):
        return None if self.previous is None else self.count - self.previous

    @property
    def label(self):
        if self.change is None:
            return ""
        if self.previous == 0 and self.count >= 2:
            return "신규"
        if self.change == 0:
            return "±0"
        return ("↑" if self.change > 0 else "↓") + str(abs(self.change))


@dataclass(frozen=True)
class Snapshot:
    leaders: tuple[Trend, ...]
    comparable: bool
    total: int
    updated: int | None
    stale: bool
    failures: int


def _events(items, now, demo):
    rows = []
    for index, item in enumerate(items):
        simulated = item.get("provider") in ("example", "scenario") or any(
            k in item for k in ("demo", "example", "scenario", "synthetic")
        )
        if simulated != demo or not item.get("title", "").strip():
            continue
        if demo:
            # 시연 시계만 이동한다. 과거 사례 검색과 원문 날짜는 변경하지 않는다.
            age = item.get("demo_minutes_ago", (index + 1) * 80 // max(len(items), 2))
            stamp = now - age * 60
        else:
            stamp = feeds.article_time(item)
            if not feeds.safe_url(item.get("url")) or stamp is None:
                continue
        if now - 2 * HOUR < stamp <= now:
            themes = set(sectors.classify(item))
            if themes:
                rows.append((stamp, item, themes))

    # 두 구간을 합쳐 묶어야 경계에서 재전송된 사건이 신규로 집계되지 않는다.
    events = []
    for stamp, item, themes in sorted(rows, key=lambda row: row[0]):
        for _, members, group in events:
            if all(sectors.same_event(member, item) for member in members):
                members.append(item)
                group.update(themes)
                break
        else:
            events.append((stamp, [item], themes))
    return [(stamp, members[0], themes) for stamp, members, themes in events]


def summarize(items, now, *, polls=(), cache=None, demo=False):
    """창은 (−120분, −60분], (−60분, 지금]. 양쪽의 성공 출처 집합이 같을 때만 증감을 보여준다."""
    current = {name for name, t in polls if now - HOUR < t <= now}
    prior = {name for name, t in polls if now - 2 * HOUR < t <= now - HOUR}
    comparable = demo or bool(current) and current == prior
    recent, previous = defaultdict(list), defaultdict(int)
    total = 0
    for stamp, item, themes in _events(items, now, demo):
        if stamp <= now - HOUR:
            for theme in themes:
                previous[theme] += 1
            continue
        total += 1
        for theme in themes:
            recent[theme].append((stamp, news.identity(item)))
    trends = [
        Trend(name, tuple(key for _, key in rows), previous[name] if comparable else None, rows[-1][0])
        for name, rows in recent.items()
    ]
    trends.sort(key=lambda t: (-(t.change or 0), -t.count, -t.latest, t.sector))
    entries = (cache or {}).values()
    latest = max(
        [row.get("succeeded") or 0 for row in entries] + [t for _, t in polls if t <= now],
        default=0,
    )
    return Snapshot(
        tuple(trends[:5]),
        comparable,
        total,
        None if demo else latest or None,
        not demo and bool(latest and now - latest >= 1200),
        sum(row["status"].startswith("실패") for row in entries) if not demo else 0,
    )
