"""제목에서 확인한 사실과 종목별 조건부 해석을 분리한다. 외부 조회 및 저장 없음."""

import re
from html import unescape

# 단순 제품명 일치를 회사에 대한 직접 언급으로 간주하지 않는다.
_COMPANY = {
    "NVDA": ("NVIDIA", "엔비디아"),
    "AMD": ("Advanced Micro Devices",),
    "AAPL": ("Apple", "애플"),
    "MSFT": ("Microsoft", "마이크로소프트"),
    "TSLA": ("Tesla", "테슬라"),
}
_PRODUCT = {
    "NVDA": ("H20", "H200", "Blackwell"),
    "AMD": ("MI308", "MI325X", "MI350"),
    "MSFT": ("Azure", "애저"),
    "AAPL": ("iPhone", "아이폰"),
}
_EARNINGS = {
    "NVDA": "데이터센터 매출과 다음 분기 전망을 비교해 AI 가속기 수요가 이어지는지 확인하세요.",
    "AMD": "데이터센터와 PC 부문의 매출을 나눠 어느 사업이 실적 변화를 이끌었는지 확인하세요.",
    "AAPL": "아이폰 매출과 서비스 매출을 나눠 기기 수요와 반복 매출의 변화를 확인하세요.",
    "MSFT": "애저 성장률과 클라우드 마진을 함께 봐야 인프라 투자 부담을 가늠할 수 있습니다.",
    "TSLA": "차량 인도량과 자동차 부문 마진을 비교해 판매량 변화가 이익으로 이어졌는지 확인하세요.",
}
_RATES = {
    "NVDA": "자금 조달 비용이 바뀌면 GPU 주문 시점도 달라질 수 있습니다. 클라우드 고객사의 투자 계획을 확인하세요.",
    "AMD": "서버 교체 비용 부담이 달라질 수 있습니다. 기업 고객의 서버 구매 계획을 확인하세요.",
    "AAPL": "할부 금리가 바뀌면 기기 교체 수요도 달라질 수 있습니다. 아이폰 월 납부액을 확인하세요.",
    "MSFT": "장기 금리 변동은 데이터센터 투자 비용에 영향을 줄 수 있습니다. 설비투자 계획을 확인하세요.",
    "TSLA": "차량 대출 금리가 바뀌면 월 납부액도 달라질 수 있습니다. 실제 할부 조건과 인도량을 확인하세요.",
}
_EXPORT = {
    "NVDA": "규제 대상이면 AI GPU 출하 시점이 달라질 수 있습니다. 대상 모델과 수출 허가 조건을 확인하세요.",
    "AMD": "인스팅트 가속기까지 적용되면 판매 가능 지역이 달라질 수 있습니다. 모델별 허가 요건을 확인하세요.",
}
_CUT = {
    "TSLA": "자동차 할부 금리까지 낮아지면 월 납부 부담이 줄어 신규 수요에 유리할 수 있습니다. 실제 할부 조건과 인도량을 확인하세요.",
    "AAPL": "기기 할부 비용이 줄면 아이폰 교체 수요를 뒷받침할 수 있습니다. 무이자 판매 비중이 높으면 효과가 작습니다.",
    "NVDA": "클라우드 기업의 조달 금리까지 내리면 GPU 구매 부담이 줄 수 있습니다. 실제 주문은 고객사의 투자 계획에 달렸습니다.",
    "AMD": "기업의 차입 비용이 낮아지면 서버 교체가 앞당겨질 수 있습니다. 데이터센터 매출에서 수요를 확인하세요.",
    "MSFT": "장기 조달 금리도 내리면 데이터센터 증설 비용 부담이 줄 수 있습니다. 애저 수요와 투자 규모를 함께 보세요.",
}
_HIKE = {
    "TSLA": "자동차 할부 금리도 오르면 월 납부 부담이 늘어 구매가 지연될 수 있습니다. 판매 할인과 자동차 마진을 확인하세요.",
    "AAPL": "할부 비용이 오르면 아이폰 교체 주기가 길어질 수 있습니다. 보상 판매와 무이자 프로모션이 부담을 줄이는지 보세요.",
    "NVDA": "클라우드 고객사의 조달 비용도 오르면 GPU 주문을 늦출 수 있습니다. 주요 고객의 투자 계획 변화를 확인하세요.",
    "AMD": "기업 차입 비용이 늘면 서버 교체가 미뤄질 수 있습니다. 데이터센터 주문 추세를 확인하세요.",
    "MSFT": "장기 조달 금리까지 오르면 데이터센터 투자 부담이 커질 수 있습니다. 애저 매출 증가와 투자 규모를 비교하세요.",
}
_TOPICS = {
    "보안": "보안 관련 소식입니다. 영향받는 제품과 버전은 공지에서 확인하세요.",
    "장애": "서비스 상태 관련 공지입니다. 영향 지역과 복구 시점을 확인하세요.",
    "지원 변경": "제품이나 기능의 지원 정책을 다룹니다. 적용 버전과 전환 기한을 확인하세요.",
    "공개·출시": "새 제품이나 기능의 공개 소식입니다. 실제 이용 가능한 시점을 확인하세요.",
    "요금·한도": "요금이나 사용 한도에 관한 소식입니다. 적용 대상과 시행일을 확인하세요.",
}
_TICKER = re.compile(r"[A-Z0-9]{1,10}(?:[.-][A-Z0-9]{1,4})?")
_PREVIEW = re.compile(
    r"\b(?:rumou?rs?|forecast|preview|might|could|may (?:cut|hike|hold|raise)|unlikely|will|denies|"
    r"proposes?|proposal|expected|expects?|would|plans?|not|to announce|to report)\b"
    r"|전망|예상|예정|검토|루머|부인|미확정|가능성|미정|아니다|않았|취소",
    re.IGNORECASE,
)


def _plain(value):
    text = unescape(str(value or "")[:1000])
    text = re.sub(
        r"<[^>]*>|(?:https?://|www\.)\S+|\S+@\S+", " ", text, flags=re.IGNORECASE
    )
    text = re.sub(r"\d{1,20}:[\w-]{20,100}|[\u202a-\u202e\u2066-\u2069]", " ", text)
    return " ".join(text.split())


def _symbols(items):
    symbols = (t.strip().upper() for t in items if isinstance(t, str))
    return {t for t in symbols if _TICKER.fullmatch(t)}


def _has(title, aliases):
    return any(
        re.search(
            r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9])", title, re.IGNORECASE
        )
        for name in aliases
    )


def _mentions(title, ticker):
    # 흔한 영어 단어와 겹치는 짧은 종목 기호는 명시적인 캐시태그만 사용한다.
    if len(ticker) <= 2 or ticker in {"ALL", "NOW", "OPEN", "FOR", "ARE", "CAN", "FED"}:
        return "직접 언급" if _has(title, ("$" + ticker,)) else ""
    if _has(title, (ticker, *_COMPANY.get(ticker, ()))):
        return "직접 언급"
    if _has(title, _PRODUCT.get(ticker, ())):
        return "제품 언급"
    return ""


def _topic(card, title):
    kind = card.get("kind", "")
    if _PREVIEW.search(title):
        return "미확정"
    if kind == "금리" and not re.search(
        r"\b(?:fomc|fed|federal reserve|interest rates?)\b|연준|기준금리",
        title,
        re.IGNORECASE,
    ):
        return ""
    if kind == "반도체 수출 규제" and not re.search(
        r"semiconductor|chips?|\bGPU\b|반도체|AI\s*칩|수출\s*(?:규제|통제)",
        title,
        re.IGNORECASE,
    ):
        return ""
    return kind


def _rate_move(text):
    """결정 동사가 분명하고 한 방향으로만 읽히는 경우에만 방향을 반환한다."""
    actions = set()
    for action, pattern in (
        ("인하", "cuts?|lowers?|reduc(?:e|es)"),
        ("인상", "raises?|hikes?|increas(?:e|es)"),
        ("동결", "holds?|keeps?|maintains?"),
    ):
        words = rf"\b(?:{pattern}) (?:interest |key |policy )?rates?\b"
        official = (
            rf"\bdecided to (?:{pattern}) the target range for the federal funds rate\b"
        )
        if re.search(
            rf"{words}|{official}|금리(?:를)?\s*{action}", text, re.IGNORECASE
        ):
            actions.add(action)
    return actions.pop() if len(actions) == 1 else ""


def _official_move(card, title):
    # 두 방향을 언급하는 비교 기사나 다른 나라의 금리 결정에는 적용하지 않는다.
    if card.get("provider") != "fed" or not re.search(
        r"issues? FOMC statement|FOMC\s*성명", title, re.IGNORECASE
    ):
        return ""
    summary = _plain(card.get("summary"))
    if _PREVIEW.search(summary) or not re.search(
        r"\bdecided to \w+ the target range for the federal funds rate\b",
        summary,
        re.IGNORECASE,
    ):
        return ""
    return _rate_move(summary)


def summary_line(card: dict) -> str:
    """뉴스 한 줄 설명. 정책 발표 여부와 실제 조치의 방향을 구별한다."""
    title = _plain(card.get("title"))
    if not title:
        return "제목이 없어 내용을 확인할 수 없습니다."
    kind = _topic(card, title)
    if kind == "미확정":
        return "전망이나 계획이 포함된 소식입니다. 실제 발표 여부를 확인하세요."
    if kind == "금리":
        move = _rate_move(title)
        if move:
            return f"기사 제목은 금리 {move}를 다룹니다. 적용 시점은 발표문에서 확인하세요."
        if re.search(r"issues? FOMC statement|FOMC\s*성명", title, re.IGNORECASE):
            move = _official_move(card, title)
            if move:
                return f"연준의 성명 요약에 금리 {move} 결정이 명시됐습니다. 시행일을 확인하세요."
            return "연준의 FOMC 성명 발표입니다. 금리 결정과 향후 정책 문구를 구분해 보세요."
        return "통화정책 관련 소식입니다. 실제 결정과 향후 정책 신호를 구분해 보세요."
    if kind == "반도체 수출 규제":
        if re.search(
            r"tighten(?:s|ed)? export|수출\s*(?:규제|통제)\s*강화", title, re.IGNORECASE
        ):
            return "반도체 수출 규제 강화에 관한 소식입니다. 허가가 필요한 제품과 예외 지역을 확인하세요."
        if re.search(
            r"(?:eases?|lifts?) export|수출\s*(?:규제|통제)\s*(?:완화|해제)",
            title,
            re.IGNORECASE,
        ):
            return "반도체 수출 규제 완화에 관한 소식입니다. 여전히 허가가 필요한 품목을 확인하세요."
        return "반도체 수출 조건 관련 소식입니다. 제품별 규제 범위와 예외가 핵심입니다."
    if kind == "실적":
        names = [t for t in _COMPANY if _mentions(title, t) == "직접 언급"]
        company = "·".join(names) if names else "기업"
        return f"{company} 실적 관련 소식입니다. 확정된 분기 수치와 향후 전망을 구분해 보세요."
    if kind in _TOPICS:
        return _TOPICS[kind]
    # 분류되지 않은 소식에는 원문과 다른 해석을 추가하지 않는다.
    snippet = _plain(card.get("summary")) or title
    return "원문 요지 · " + (snippet[:86] + "…" if len(snippet) > 86 else snippet)


def impact_rows(
    card: dict,
    holdings: tuple[str, ...],
    watchlist: tuple[str, ...],
    *,
    private: bool = False,
    limit: int = 3,
) -> list[tuple[str, str]]:
    """제목에 직접 언급된 종목을 먼저 표시한다. 관련 근거가 없으면 생략한다."""
    title = _plain(card.get("title"))
    if not title or limit < 1:
        return []
    kind = _topic(card, title)
    owned = _symbols(holdings)
    universe = owned | _symbols(watchlist)
    linked = {}
    if kind == "금리":
        move = _official_move(card, title)
        linked = {"인하": _CUT, "인상": _HIKE}.get(move, _RATES)
    elif kind == "반도체 수출 규제":
        linked = _EXPORT
    # 공통 기사 분석을 거친 카드는 그 결과에 연결된 종목부터 사용한다.
    # 독립된 캘린더 미리보기는 제목과 기존 업종별 시나리오를 사용한다.
    connections = card.get("links")
    rows = []
    for ticker in universe:
        if connections is not None and ticker not in connections:
            continue
        evidence = _mentions(title, ticker)
        connection = connections.get(ticker, "") if connections else ""
        relation, _, reason = connection.partition(" · ")
        if relation == "직접 언급" and not evidence:
            evidence = "요약에 직접 언급"
        point = reason or connection
        if ticker in linked:
            point = linked[ticker]
        elif not evidence:
            if not point:
                continue
        elif kind == "실적":
            point = _EARNINGS.get(
                ticker, "매출과 영업이익을 직전 분기 및 회사 전망과 비교하세요."
            )
        elif kind == "미확정":
            point = "실제 시행 여부가 불분명합니다. 회사 공시 전에는 실적 영향을 판단하기 어렵습니다."
        elif not point and kind in _TOPICS:
            point = "이용 범위와 비용의 변화가 매출이나 이익에 미치는 영향은 아직 불분명합니다."
        elif not point:
            point = "제목만으로 실적에 미치는 영향을 판단하기 어렵습니다. 회사의 후속 공시를 확인하세요."
        label = ""
        if private is True:
            label = "보유 " if ticker in owned else "관심 "
        line = f"{label}{ticker} · {evidence or '간접 영향'} · {point}"
        # 단체방에서는 표시 순서로도 보유 여부를 구분할 수 없게 한다.
        rows.append(
            (not evidence, private is True and ticker not in owned, ticker, line)
        )
    return [(ticker, line) for _, _, ticker, line in sorted(rows)[:limit]]


def impact_lines(card, holdings, watchlist, *, private=False, limit=3):
    """캘린더 등의 문자 전용 미리보기. 전송 시에는 같은 순서의 기호도 사용한다."""
    return [
        line
        for _, line in impact_rows(
            card, holdings, watchlist, private=private, limit=limit
        )
    ]
