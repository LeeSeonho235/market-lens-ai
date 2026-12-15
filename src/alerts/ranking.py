"""웹의 공통 섹터 분석 결과에 Actions의 구독·제외 범위를 적용한다."""

from src.briefing.sectors import analyze


def assess(item, settings, now, corroborated=False):
    """알림 점수·과거 수익률·보도량을 서로 독립적으로 취급한다."""
    text = " ".join((item["title"], item.get("summary") or "")).casefold()
    if any(term.casefold() in text for term in settings.exclude):
        return None
    card = analyze(
        item,
        settings.tracked,
        settings.sectors,
        keywords=settings.keywords,
        now=now,
        corroborated=corroborated,
    )
    return card if card and card["related"] else None
