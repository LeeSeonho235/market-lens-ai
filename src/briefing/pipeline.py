"""공개 기사와 로컬 분석 결과를 묶는다. 사용자가 선택하기 전에는 모델 호출이 없다."""

from dataclasses import dataclass

from src.briefing import impact
from src.data import news

NOTICE = "Pandas <4.0 read_csv 지원 종료"
FILTERS = (
    "전체",
    "우선 확인",
    "기술 변경",
    "관심 기업",
    "프로젝트 영향",
    "금융 분석 가능",
    "읽지 않음",
    "관심 없음",
)


def examples():
    return [
        {
            "title": NOTICE,
            "provider": "example",
            "source": "가상 공지",
            "summary": "Pandas 4.0 미만 환경에서 CSV 읽기 기능의 지원이 끝난다고 가정합니다.",
        }
    ] + impact.samples()


def filtered(cards, choice, feedback):
    def accept(c):
        flag = feedback.get(c["key"])
        if choice == "관심 없음":
            return flag == "hidden"
        if flag == "hidden":
            return False
        return {
            "전체": True,
            "우선 확인": c["priority"] == "P0",
            "기술 변경": c["kind"] in ("지원 변경", "요금·한도", "장애", "공개·출시")
            or bool(c.get("tag")),
            "관심 기업": c["company_match"] or bool(c["targets"]),
            "프로젝트 영향": bool(c["projects"] or c["evidence"]),
            "금융 분석 가능": bool(c["targets"]),
            "읽지 않음": flag != "read",
        }[choice]

    return [c for c in cards if accept(c)]


@dataclass
class Edition:
    items: list
    cards: list
    steps: list


def build(items, profile, inventory):
    unique = news.dedup(items)
    cards = impact.rank(unique, profile, inventory=inventory, view="all")
    evidence = [ev for c in cards for ev in c["evidences"]]
    steps = [
        ("뉴스 입력", f"{len(items)}건"),
        ("기사 통합", f"{len(unique)}건"),
        (
            "프로필 대조",
            f"{sum(bool(c['tools'] or c['projects'] or c['company_match']) for c in cards)}건 기술·기업·프로젝트",
        ),
        ("프로젝트", f"{inventory.files}개 파일" if inventory else "입력 오류 · 생략"),
        ("버전 대조", f"{sum(e['affected'] is not None for e in evidence)}건 판정"),
        ("금융 후보", f"{sum(bool(c['targets']) for c in cards)}건 · 선택 대기"),
        ("브리핑", f"{len(cards)}건 선정"),
    ]
    return Edition(unique, cards, steps)
