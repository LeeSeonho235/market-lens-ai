"""뉴스·시연 분리, 출처 통합, 필터링. 사용자가 선택하기 전에는 모델 호출이 없다."""

from dataclasses import dataclass

from src import scenarios
from src.briefing import impact, sectors
from src.data import news

FILTERS = ("전체", "관심 뉴스", "우선 확인", "내 종목", "금융 분석 가능", "읽지 않음", "관심 없음")


def examples():
    # 가상 시계는 트렌드에만 사용한다. 비교 기준일과 저장 시연의 실제 날짜는 변경하지 않는다.
    examples = [
        ("연준 기준금리 25bp 인하 결정", "금리 결정 이후 소비자 대출 여건을 살펴보는 연습입니다.", 7),
        ("클라우드 사업자, 신규 데이터센터 건설 계획 공개", "투자 계획 단계이며 설비 계약 여부는 알려지지 않았습니다.", 13),
        ("전기차 충전소 전력 요금 변경", "충전 비용 변화가 전기차 이용자에게 미칠 영향을 살펴봅니다.", 23),
        ("반도체 기업, 메모리 생산 라인 확장", "수요에 대응하기 위한 설비 투자 사례입니다.", 31),
        ("물류센터의 배송 로봇 도입 확대", "자동화 투자가 운송 비용을 바꾸는 경로를 살펴봅니다.", 42),
        ("전기차 배터리 재활용 설비 증설", "원자재 회수와 조달 비용을 함께 살펴봅니다.", 52),
        ("지역 은행의 중소기업 대출금리 변경", "대출 수요와 마진의 관계를 살펴봅니다.", 69),
        ("태양광 발전소 전력 공급 확대", "전력 시장과 생산 비용을 살펴봅니다.", 74),
        ("AI 클라우드 서비스 신규 공개", "가동률과 고객 확보 여부를 살펴봅니다.", 95),
    ]
    items = [
        dict(title=title, provider="example", source="가상 예시", url="", summary=summary,
             published_at_utc="", demo_minutes_ago=age)
        for title, summary, age in examples
    ]
    # 미래 시세를 만들지 않고 저장 가격 이후의 새 사건을 가정한다.
    items[0]["published_at_utc"] = "2026-12-15T16:00:00Z"
    case = scenarios.by_id("nvda_remote_access")
    source = case["news"][0]
    items.append(dict(source, provider="scenario", scenario=case["id"], demo_minutes_ago=18,
                      published_at_utc=source["published_at"],
                      summary_ko="미국, 해외 AI 칩 원격 접속에 수출 규제 적용"))
    return items


def filtered(cards, choice, feedback):
    def accept(card):
        flag = feedback.get(card["key"])
        if choice == "관심 없음":
            return flag == "hidden"
        if flag == "hidden":
            return False
        return {
            "전체": True,
            "관심 뉴스": card["related"],
            "우선 확인": card["score"] >= 80,
            "내 종목": bool(card["links"]),
            "금융 분석 가능": bool(card["targets"]),
            "읽지 않음": flag != "read",
        }[choice]

    return [card for card in cards if accept(card)]


@dataclass
class Edition:
    items: list
    cards: list
    steps: list


def build(items, profile, *, now=None):
    groups = []
    for item in items:
        if not sectors.editorial(item):
            continue
        for group in groups:
            if all(sectors.same_event(member, item) for member in group):
                group.append(item)
                break
        else:
            groups.append([item])
    cards = []
    for group in groups:
        primary = max(group, key=lambda i: (bool(i.get("official")), i.get("published_at_utc") or ""))
        confirmed = any(sectors.independent(primary, other) for other in group if other is not primary)
        card = impact.assess(primary, profile, now=now, corroborated=confirmed)
        card["group_keys"] = {news.identity(i) for i in group}
        card["group_urls"] = {i.get("url") for i in group if i.get("url")}
        cards.append(card)
    cards.sort(key=lambda c: (c["score"], c.get("published_at_utc") or c.get("seen_at_utc") or ""), reverse=True)
    steps = [
        ("입력", f"피드 {len(items)}건"),
        ("사건 통합", f"same_event · {len(groups)}건"),
        ("섹터 분류", f"sectors.analyze · {sum(bool(c['sectors']) for c in cards)}건 분류"),
        ("관련성", f"종목·섹터 등 {sum(c['related'] for c in cards)}건"),
        ("금융 후보", f"{sum(bool(c['targets']) for c in cards)}건 · 분석 선택 대기"),
    ]
    return Edition([g[0] for g in groups], cards, steps)
