"""공통 분석에 웹의 관심 목록과 과거 시연 재생 조건을 덧붙인다."""

import config
from src import scenarios
from src.briefing import sectors
from src.data.http import short_hash
from src.data import news


def assess(item, profile, *, now=None, corroborated=False):
    card = sectors.analyze(item, profile.tickers, profile.sectors,
                           keywords=profile.companies, now=now, corroborated=corroborated)
    if not card:
        return None
    event, targets = sectors.market(item, sectors.article_text(item), [
        t for t in profile.tickers if t in config.TICKERS
    ])
    hold = "확정된 사건 유형과 직접 비교할 종목이 부족합니다."
    if item.get("provider") == "scenario" and item.get("scenario"):
        saved = scenarios.by_id(item["scenario"])["ticker"]
        targets = [t for t in targets if t == saved]
        hold = f"저장된 시연의 분석 종목은 {saved}입니다."
    elif item.get("provider") == "example":
        targets = []
        hold = "가상 입력은 금융 예측에 사용하지 않습니다."
    score = card["score"]
    why = []
    if active := sorted(set(profile.sectors).intersection(card["sectors"])):
        why.append("관심 섹터 · " + ", ".join(active))
    if targets:
        why.append("분석 후보 · " + ", ".join(targets))
    return dict(card, key=short_hash(news.identity(item)), targets=targets, hold=hold,
                event=event, why=why, priority="P0" if score >= 80 else "P1" if score >= 60 else "P2")
