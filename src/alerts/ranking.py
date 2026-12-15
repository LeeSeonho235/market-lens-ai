"""알림 전용 점수. 시연 시나리오, 세션 프로필, 모델 호출 없이 공개 저장소만 대조한다."""

import re
from datetime import datetime, timedelta

import config
from src.briefing import impact, project

TOPICS = {
    **impact.TOPICS,
    "반도체": [*impact.TOPICS["반도체"], "semiconductor", "semiconductors"],
    "금리": [
        "금리",
        "FOMC",
        "연준",
        "Federal Reserve",
        "Fed",
        "interest rate",
        "interest rates",
    ],
    "환율": ["환율", "exchange rate", "forex", "USD/KRW"],
    "머신러닝": ["머신러닝", "머신 러닝", "machine learning"],
    "AI Agent": ["AI agent", "AI agents", "AI 에이전트"],
}
SKIP = re.compile(
    r"\b(?:ad|sponsored|advertisement|promo code|buy now|price target|rumou?rs?|"
    r"forecast|predicts?|preview|speculation|could|might|denies|denied|unlikely|"
    r"expected to|plans? to|weighs|proposes|to consider|considering|"
    r"(?:to|will) (?:report|announce|post)|earnings (?:call|date))\b|"
    r"(?:stock|shares?) (?:rise|fall|jump|drop|gain|slip|surge|sink|price)|"
    r"광고|협찬|목표[ ]?주가|주가.{0,8}(?:상승|하락|급등|급락)|전망|검토 중|예상|루머|추측|가능성|미확정|실적 발표 예정",
    re.IGNORECASE,
)
TODO = {kind: todo for kind, _, todo in impact.RULES}
TODO.update(
    {
        "반도체 수출 규제": TODO["규제"],
        "보안": "공지의 영향 범위와 실제 배포 버전을 대조하고 패치 및 우회 방법을 확인하세요.",
        "관련 소식": "원문에서 적용 대상과 발표 시점을 확인하세요.",
    }
)
MARKET = {
    "export_control": ("반도체 수출 규제", 25, 20),
    "fomc": ("금리", 25, 20),
    "earnings": ("실적", 22, 15),
}


def inventory():
    # 실행기의 설치 목록은 Streamlit의 설치 목록과 다르다. 저장소 고정 버전만 쓴다.
    inv = project.scan()
    for dep in inv.packages.values():
        dep.installed = ""
    return inv


def _market(item, title, tickers):
    # 기존 금융 분석 함수는 지원 종목만 받는다. 알림용 사용자 종목은 아래에서 다룬다.
    known = [t for t in tickers if t in config.TICKERS]
    event, _ = impact.market(
        item, re.sub(r"\bFed\b", "Federal Reserve", title, flags=re.IGNORECASE), known
    )
    if not event and not item.get("package") and not impact.PREVIEW.search(title):
        if item.get("provider") == "fed" and re.search(
            r"issues FOMC statement", title, re.IGNORECASE
        ):
            event = "fomc"
        elif (
            item.get("provider") == "bis"
            and re.search(r"semiconductor|chip", title, re.IGNORECASE)
            and re.search(
                r"implementation of .*controls|licensing requirement",
                title + " " + (item.get("summary") or ""),
                re.IGNORECASE,
            )
            and not re.search(r"propos|request for comment", title, re.IGNORECASE)
        ):
            event = "export_control"
        elif tickers and re.search(
            r"\b(?:reports?|announces?|posts?)\b.{0,60}(?:quarter|financial) results|실적.{0,5}발표",
            title,
            re.IGNORECASE,
        ):
            event = "earnings"
    if not event or (event == "earnings" and not tickers):
        return "", ""
    # 같은 발표의 보도는 통합하되 반대 방향의 정책과 후속 정정은 별도로 취급한다.
    key = event
    if event != "fomc":
        key += "/" + ",".join(sorted(tickers))
    if event == "export_control" and re.search(
        r"\b(?:eas(?:e|ing)|lift|relax)|완화|해제", title, re.IGNORECASE
    ):
        key += "/ease"
    if re.search(
        r"revision|revises?|correct(?:ion|s|ed)|follow-up|정정|수정 발표|후속|추가 발표",
        title,
        re.IGNORECASE,
    ):
        key += "/revision"
    return event, key


def _change(text):
    if re.search(
        r"\b(?:CVE-\d{4}-\d+|GHSA-|vulnerabilit|security (?:advisory|fix|patch))|취약점",
        text,
        re.IGNORECASE,
    ):
        return "보안"
    if re.search(
        r"support (?:ends|ending)|end(?:s|ing)? (?:of )?support|remov(?:es|ed) .{0,20}(?:API|\w+_\w+)|지원 중단",
        text,
        re.IGNORECASE,
    ):
        return "지원 변경"
    if re.search(r"(?:API|모델).{0,25}(?:가격|price)", text, re.IGNORECASE):
        return "요금·한도"
    for kind, pattern, _ in impact.RULES:
        if kind in ("지원 변경", "요금·한도", "장애", "공개·출시") and re.search(
            pattern, text, re.IGNORECASE
        ):
            if (
                kind == "지원 변경"
                and re.search(r"\bretir", text, re.IGNORECASE)
                and not re.search(
                    r"\b(?:API|SDK|model|version|service)\b", text, re.IGNORECASE
                )
            ):
                continue
            return kind
    return "관련 소식"


def _evidence(inv, item):
    if not inv:
        return None
    for ev in inv.match_all(item):
        if ev["imports"] or ev["requirements"]:
            # OpenAI라는 회사명만으로 같은 이름의 생성자 사용을 추정하지 않는다.
            if ev["package"] == "openai" and "OpenAI(" not in item["title"] + (
                item.get("summary") or ""
            ):
                ev["calls"] = [
                    call for call in ev["calls"] if not call.startswith("OpenAI()")
                ]
            return ev
    return None


def _project_note(ev):
    status = {True: "영향 범위 일치", False: "영향 범위 밖", None: "적용 여부 미확인"}
    facts = [
        ev["package"],
        "고정 버전 " + (ev["pinned"] or "미확인"),
        ev["spec"],
        status[ev["affected"]],
    ]
    if ev["calls"]:
        facts.append("호출 후보 " + ev["calls"][0])
    elif ev["imports"]:
        facts.append("import " + ev["imports"][0])
    return " · ".join(filter(None, facts))


def _technical(kind, text, ev):
    if ev and ev["affected"] is False:
        return 0, 0
    if kind == "공개·출시":
        return 10, 5
    if kind == "관련 소식":
        return 0, 0
    if kind == "장애":
        return (
            (6, 3)
            if re.search(r"\b(?:resolved|restored)\b|복구|정상화", text, re.IGNORECASE)
            else (22, 20)
        )
    if kind == "요금·한도":
        if not re.search(
            r"chang|new pricing|increas|reduc|cut|rais|변경|인상|인하|개편",
            text,
            re.IGNORECASE,
        ):
            return 5, 0
        return 18, 14
    # 취약점 또는 지원 종료. 해당 버전에서 해당 호출까지 확인될 때만 최대 영향점.
    if ev and ev["affected"]:
        return (25 if ev["calls"] else 23), 20
    if kind == "보안" and re.search(
        r"critical|zero.day|actively exploited|긴급|악용", text, re.IGNORECASE
    ):
        return 22, 20
    return (20 if ev and ev["calls"] else 18), 15


def assess(item, settings, inv, now, corroborated=False):
    """실제 수집 및 발행 시각 검증을 마친 기사 1건을 평가한다."""
    title = item["title"]
    text = title + " " + (item.get("summary") or "")
    if SKIP.search(title) or impact.matches(text, settings.exclude):
        return None
    tickers = [
        t
        for t in dict.fromkeys(t.upper() for t in settings.tickers)
        if impact.matches(title, config.TICKER_ALIASES.get(t, [t]))
    ]
    keywords = any(
        impact.matches(text, TOPICS.get(term, [term])) for term in settings.keywords
    )
    market, event = _market(item, title, tickers)
    ev = None
    if market:
        kind, effect, severity = MARKET[market]
    elif item.get("provider") == "openai_status":
        # ChatGPT 웹 장애를 이 저장소에서 사용하는 SDK 장애로 단정하지 않는다.
        kind = "장애"
        if impact.matches(title, ["API", "APIs"]):
            ev = _evidence(inv, item)
            effect, severity = _technical(kind, text, ev)
        else:
            effect, severity = 10, 5
    else:
        kind = _change(text)
        if kind != "관련 소식":
            ev = _evidence(inv, item)
        effect, severity = _technical(kind, text, ev)
        if item.get("package") and item.get("tag"):
            event = f"release/{item['package']}/{item['tag']}"
        elif cve := re.search(r"\bCVE-\d{4}-\d{4,}\b", text, re.IGNORECASE):
            event = cve[0].upper()
            if re.search(r"actively exploited|악용", title, re.IGNORECASE):
                event += "/exploited"
            elif re.search(r"patch|fixed|패치", title, re.IGNORECASE):
                event += "/patch"
    if not (tickers or keywords or (ev and (ev["spec"] or ev["calls"]))):
        return None

    age = now - datetime.fromisoformat(item["published_at_utc"])
    freshness = (
        10 if age <= timedelta(hours=2) else 7 if age <= timedelta(hours=6) else 3
    )
    relation = "관심 종목" if tickers else "관심 분야" if keywords else "저장소 사용"
    factors = [
        (relation, 25),
        (kind + " 영향", effect),
        ("긴급성", severity),
        ("공식 출처", 15) if item["official"] else ("일반 보도", 8),
        ("최신성", freshness),
        ("복수 출처", 5 if corroborated else 0),
    ]
    todo = TODO[kind]
    if ev and ev["affected"] is False:
        todo = "저장소의 고정 버전은 공지 범위 밖입니다. 실제 배포 버전도 확인하세요."
    return dict(
        item,
        kind=kind,
        event=event,
        tickers=tickers,
        todo=todo,
        project=_project_note(ev) if ev else "",
        score=sum(points for _, points in factors),
        reasons=[f"{name} {points}점" for name, points in factors if points],
    )
