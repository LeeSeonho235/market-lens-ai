"""피드의 사실과 조건부 산업 경로를 분리한 공통 규칙. 네트워크·모델·프로필 DB를 읽지 않는다."""
from datetime import UTC, datetime
from functools import lru_cache
import re
from urllib.parse import urlsplit

import config
from src.analysis.reaction_evidence import Insufficient, fed_move
from src.analysis.textsim import similarity

CHIP, SW, CLOUD, QUANTUM, CYBER, EV, ROBOT, POWER, FIN, FOOD, AGRI, RETAIL, HEALTH, SHIP = SECTORS = (
    "반도체", "소프트웨어·SaaS", "AI·클라우드", "양자컴퓨팅", "사이버보안", "전기차·배터리",
    "로봇·자동화", "전력·에너지", "금융", "식품·음료", "농업·원자재", "유통·소비재",
    "헬스케어", "운송·물류",
)

# 하위 주제는 대표 섹터 하나에 귀속한다. 실명 언급과 산업 가설은 별도로 보관한다.
THEMES = {
    CHIP: r"반도체|메모리|웨이퍼|파운드리|semiconductor|\b(chips?|gpu|hbm|dram|foundry)\b",
    SW: r"소프트웨어|구독료|software|\bsaas\b|enterprise apps?|subscription fees?",
    CLOUD: r"클라우드|인공지능|\b(ai|azure|openai|gemini|cloud|llm)\b|artificial intelligence|데이터\s*센터|data[- ]?cent(er|re)",
    QUANTUM: r"양자\s*(컴퓨|오류|정보|연산|기술|암호)|\bquantum\b|qubit|큐비트",
    CYBER: r"보안|해킹|랜섬웨어|정보\s*유출|cyber|data breach|ransomware|vulnerabilit|security incident|CVE-\d+",
    EV: r"전기차|전기자동차|배터리|리튬|electric vehicles?|\bevs?\b|batter(y|ies)|lithium",
    ROBOT: r"로봇|자동화|스마트팩토리|robot|automation|humanoid|smart factory",
    POWER: r"전력|전기료|에너지|원유|정유|태양광|천연가스|전력망|\b(grid|power|energy|oil|electricity|solar)\b|natural gas",
    FIN: r"금융|통화정책|금리|연준|은행|환율|보험|fomc|federal reserve|\bfed\b|interest rates?|banking|\bbanks?\b|forex|exchange rate",
    FOOD: r"식품|음료|밀가루|제분|제빵|라면|곡물가공|food|beverage|flour|bread|noodles?|bakery|dairy|meat",
    AGRI: r"농업|농산|원자재|곡물|옥수수|대두|(?:^|\s)밀(?:\s|가|값|$)|wheat|soybean|grain|agricult|corn\b|crop|harvest|commodity",
    RETAIL: r"유통|소매|소비재|스마트폰|이커머스|retail|consumer goods|smartphone|e-commerce",
    HEALTH: r"헬스케어|의약|신약|제약|의료|임상|biotech|healthcare|pharma|drug approval|clinical trial",
    SHIP: r"물류|해운|운송|항공|운임|항만|freight|logistics|shipping|airline|transportation|container port",
}
INDUSTRY = {"NVDA": CHIP, "AMD": CHIP, "AAPL": RETAIL, "MSFT": SW, "TSLA": EV}
BUILD = r"(?:데이터\s*센터|data[- ]?cent(?:er|re)|AI 인프라).{0,55}(?:확장|증설|투자|건설|건립|신설|expand|expansion|build|invest)|(?:build|expand|invest).{0,40}data[- ]?cent"
WHEAT = r"(?:밀(?:가루)?\s*(?:값|가격|시세)|소맥|wheat).{0,25}(?:상승|급등|오르|인상|ris\w*|surge\w*|jump\w*|climb\w*)"
BREACH = r"침해|해킹|정보\s*유출|보안\s*사고|랜섬웨어|사이버\s*공격|data breach|cyberattack|ransomware|security incident"
PREVIEW = r"\b(?:previews?|rumou?rs?|forecast|predicts?|speculation|could|might|denies|denied|unlikely|upcoming|expected to|plans? to|weighs|proposes?|debate|to consider|considering|minutes|commentary|(?:to|will) (?:report|announce|post)|earnings (?:call|date))\b|전망|검토 중|예상(?:치)?\s*(?:발표|실적)|루머|추측|가능성|미확정|예정|의사록|해설|논의"
EXPORT = r"export (?:regulations?|controls?|restrictions?|licen[cs])|remote[- ]access control|수출\s*(?:통제|규제|허가)|implementation of .*controls"
OUTAGE = r"장애|접속 불가|서비스 중단|중단 사태|outage|downtime|disruption|degraded|elevated error|unavailable"
BUSINESS = BREACH + "|" + OUTAGE + r"|규제|피해|매출|가격 인상|요금|고객|비용|revenue|customer impact|price increase|pricing|regulat|exploited"

def _has(pattern, text):
    return re.search(pattern, text, re.I) is not None


def matches(text, words):
    return [w for w in words if w and _has(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", text)]


def article_text(item):
    return (item.get("title", "") + " " + (item.get("summary") or "")).strip()


def _names(text, pool):
    result = []
    for t in pool:
        aliases = config.TICKER_ALIASES.get(t, [t])[:3]
        if t == "AAPL" and _has(r"apple (?:juice|pie|orchard|harvest|crop|cider|fruit)", text):
            aliases = ["aapl", "애플"]
        if matches(text, aliases):
            result.append(t)
    return result


def editorial(item):
    title, text = item.get("title", "").strip(), article_text(item)
    if _has(r"pricing guide|read_csv|개발자 안내", title) and not _has(BREACH + "|" + OUTAGE + r"|요금 변경|price increase|pricing changes?", text):
        return False
    if not title or _has(r"\b(?:sponsored|advertisement|promo code|buy now|price target)\b|광고|협찬|목표\s*주가", title):
        return False
    developer = item.get("package") or item.get("provider") in ("github", "ghsa", "python") or _has(
        r"(?:sdk|api|python|pandas|langgraph|streamlit|library|패키지|라이브러리).*(?:release|update|버전|릴리스|출시|업데이트|설치|사용법|배포)|\b(?:tutorial|how to|quickstart|changelog)\b|개발\s*(방법|가이드)|사용법", title
    )
    return not developer or _has(BUSINESS, text)


def classify(item):
    if not editorial(item):
        return []
    text = article_text(item)
    if _has(BUILD, text):
        return [CLOUD, CHIP, POWER]
    if _has(WHEAT, text):
        return [AGRI, FOOD]
    if _has(BREACH, text):
        return list(dict.fromkeys([CYBER, SW] + [k for k, p in THEMES.items() if _has(p, text)]))[:3]
    labels = [k for k, p in THEMES.items() if _has(p, text)]
    if _has(THEMES[QUANTUM], text):
        labels.insert(0, QUANTUM)
    if item.get("provider") == "cisa":
        labels.append(CYBER)
    if item.get("provider") == "efsa" and _has(r"food|salmonella|listeria|milk|dairy|poultry|nutrition|honey|dietary|egg products?", text):
        labels.append(FOOD)
    if _has(OUTAGE, text) or item.get("provider") == "openai_status":
        labels.append(SW)
    labels += [INDUSTRY[t] for t in _names(text, INDUSTRY)]
    return list(dict.fromkeys(labels))[:3]


# sector / direct / direction / horizon / channel / conditional explanation / reversal / observable
def _path(sector, direct, direction, horizon, channel, reason, condition, indicator):
    return dict(sector=sector, direct=direct, direction=direction, horizon=horizon,
                channel=channel, reason=reason, condition=condition, indicator=indicator)


BASE = {
    CHIP: ("수요", "주문이 달라지면 생산 가동률과 칩 판매량이 달라질 수 있습니다.", "기존 재고로 대응하면 신규 주문 효과가 작습니다.", "출하량·재고일수"),
    SW: ("매출", "이용 범위 변화가 유료 구독 유지율과 갱신 매출로 이어질 수 있습니다.", "장기 계약이면 반영이 늦어집니다.", "순매출 유지율·해지율"),
    CLOUD: ("투자", "컴퓨팅 사용량과 설비 확장 속도에 따라 인프라 비용이 달라집니다.", "기존 용량에 여유가 있으면 투자가 지연됩니다.", "설비투자·서버 가동률"),
    QUANTUM: ("투자", "연구 성과가 재현되면 실증 투자가 이어질 수 있습니다. 유료 계약과 상용화는 별도 확인이 필요합니다.", "실험실 결과만으로 기존 암호에 대한 실제 위협이나 매출을 판단할 수 없습니다.", "독립 재현·오류율·유료 계약"),
    CYBER: ("원가", "보호 조치가 필요하면 점검·복구 비용이 늘 수 있습니다.", "영향 자산이 적으면 추가 비용이 작습니다.", "피해 범위·복구 일정"),
    EV: ("수요", "차량 수요의 변화는 배터리 발주와 공장 가동률에 이어질 수 있습니다.", "재고 소진이나 보조금 변화에 따라 반영 시점이 달라집니다.", "인도량·재고·배터리 단가"),
    ROBOT: ("투자", "자동화 설비가 실제 설치되면 초기 투자와 유지보수 수요가 생깁니다.", "실증이 양산 발주로 이어지지 않을 수 있습니다.", "수주잔고·인도 대수"),
    POWER: ("원가", "전력비와 연료비는 생산 비용과 설비 수익성에 영향을 줄 수 있습니다.", "고정 요금 계약은 비용 변화를 늦춥니다.", "도매 전력가·연료비"),
    FIN: ("수요", "시장금리가 바뀌면 대출 이자와 기업의 자금 조달 비용이 달라질 수 있습니다.", "장기금리가 다르게 움직이면 전달 효과가 약해집니다.", "국채금리·대출금리·신용 스프레드"),
    FOOD: ("원가", "식재료 조달 비용과 판매 단가의 차이가 마진을 바꿀 수 있습니다.", "판가와 환율, 재고 수준에 따라 달라집니다.", "매출총이익률·판매량"),
    AGRI: ("수요", "작황과 재고 변화가 공급량과 계약 단가에 반영될 수 있습니다.", "수입 물량이 부족분을 메울 수 있습니다.", "생산량·기말 재고·선물가격"),
    RETAIL: ("매출", "판매량과 객단가의 변화가 유통 매출로 이어질 수 있습니다.", "할인 폭이 크면 매출과 이익의 방향이 다릅니다.", "동일점 매출·객단가"),
    HEALTH: ("규제", "허가 여부와 보험 적용 범위가 판매 가능한 시장을 바꿀 수 있습니다.", "추가 심사나 급여 제한으로 출시가 지연될 수 있습니다.", "허가 결정·처방량"),
    SHIP: ("원가", "운송 시간과 운임 변화는 물류비와 납품 일정에 영향을 줄 수 있습니다.", "장기 운송 계약은 단기 변동을 줄입니다.", "운임지수·정시 도착률"),
}


def paths_for(text, labels, kind):
    if _has(BUILD, text):
        return [
            _path(CLOUD, "직접", "불리", "단기", "투자", "증설 계획이 집행되면 클라우드 사업자의 설비 지출이 매출보다 먼저 늘 수 있습니다.", "계획 발표만으로 발주가 확정되지 않습니다.", "설비투자 집행액·착공"),
            _path(CHIP, "간접", "유리", "중기", "수요", "발주로 이어지면 서버와 메모리 수요가 늘 수 있습니다.", "기존 서버 재배치나 일정 연기로 발주가 줄 수 있습니다.", "서버 주문·메모리 출하량"),
            _path(POWER, "간접", "유리", "중기", "수요", "전력과 냉각 설비 발주가 늘 가능성이 있습니다.", "전력망 접속 지연과 인허가가 변수입니다.", "전력 계약·냉각 설비 수주"),
            _path(CLOUD, "직접", "유리", "장기", "매출", "새 용량이 유료 사용으로 이어지면 서비스 매출이 늘 수 있습니다.", "가동률이 낮으면 감가상각 부담이 커집니다.", "가동률·클라우드 매출"),
        ]
    if _has(WHEAT, text):
        return [
            _path(FOOD, "간접", "불리", "단기~중기", "원가", "밀 가격 상승은 제분·제빵·라면 업체의 재료비 부담으로 이어질 수 있습니다.", "선물 헤지, 재고 기간, 환율, 판매가격 전가 여부에 따라 시점과 방향이 달라집니다.", "밀 선물·환율·가공식품 판가"),
            _path(AGRI, "직접", "혼재", "단기", "매출", "밀 생산자의 판매 단가가 오를 수 있지만 수확량도 봐야 합니다.", "이미 판매 가격을 고정했거나 작황이 나쁘면 효과가 제한됩니다.", "산지 출하량·계약 단가"),
        ]
    if _has(BREACH, text):
        return [
            _path(SW, "직접", "불리", "단기", "원가", "피해 기업에 복구비와 고객 보상 부담이 생길 수 있습니다.", "영향 범위가 작고 신속히 복구되면 비용이 줄어듭니다.", "복구 기간·피해 고객 수"),
            _path(SW, "직접", "불리", "중기", "매출", "서비스 신뢰 저하는 고객 이탈과 갱신 매출 감소로 이어질 수 있습니다.", "실제 해지와 계약 갱신 결과에 따라 달라집니다.", "고객 이탈률·갱신율"),
            _path(CYBER, "간접", "판단 보류", "중기", "수요", "보안 솔루션 수요가 늘 수 있지만 개별 공급자의 수주 여부는 확인되지 않았습니다.", "내부 대응이나 기존 계약으로 해결할 수 있습니다.", "추가 보안 예산·수주 공시"),
        ] + [_generic(s) for s in labels[2:]]
    if kind == "반도체 수출 규제":
        return [_path(CHIP, "직접", "혼재", "단기~중기", "규제", "수출 허가 범위가 바뀌면 대상 칩의 출하 일정과 매출 인식 시점이 달라질 수 있습니다.", "예외 허가와 대체 시장 확보 여부에 따라 영향이 달라집니다.", "대상 품목·허가 건수·지역별 매출")] + [_generic(s) for s in labels if s != CHIP]
    if kind == "장애":
        return [_path(labels[0], "직접", "불리", "단기", "매출", "사용량 감소와 장애 보상으로 서비스 매출이 줄 수 있습니다.", "복구 시간과 계약상 보상 기준에 따라 달라집니다.", "장애 지속 시간·서비스 보상")] + [_generic(s) for s in labels[1:]]
    if kind == "실적" and labels:
        return [_path(labels[0], "직접", "판단 보류", "단기", "매출", "공시 매출의 변화를 판매량과 단가로 나눠 확인해야 합니다.", "일회성 손익이 크면 이익 변화가 영업 흐름과 다를 수 있습니다.", "매출·영업이익률·예상 EPS 대비 차이")] + [_generic(s) for s in labels[1:]]
    return [_generic(s) for s in labels]


def _generic(sector):
    return _path(sector, "직접", "판단 보류", "중기", *BASE[sector])


def market(item, text, tickers):
    """발표 유형 판정과 수익률 표본 적합성 판정은 별도다."""
    if item.get("package") or _has(PREVIEW + r"|\b(?:would|not|if)\b|부인|미정", item["title"]):
        return "", []
    if _has(r"\bfed\b|fomc|federal reserve|연준", text) and _has(
        r"(?:raise|cut|hold|keep|lower|maintain|reduce|increase|leave)\w*.{0,40}(?:rate|target range)|금리.{0,15}(?:인상|인하|동결)|issues? FOMC statement|FOMC 성명 발표", text
    ):
        return "fomc", list(tickers)
    if (_has(EXPORT, text) and _has(THEMES[CHIP], text)
            and _has(r"\bBIS\b|\bUS\b|U\.S\.|미국|Commerce Department", text)
            and _has(r"issues?|issued|impos|restricts|tighten|announc|licen[cs](?:e|ing) requirement|eases?|발표|시행|강화|완화|implementation", text)):
        explicit = _names(text, ("NVDA", "AMD"))
        return "export_control", [t for t in tickers if t in (explicit or ("NVDA", "AMD"))]
    if _has(r"(reports?|announces?|posts?).{0,60}(earnings|quarterly results|quarter.{0,25}results|financial results)|실적.{0,6}발표|EPS.{0,30}(?:상회|하회|부합|beat|miss)", text):
        return "earnings", _names(text, tickers)
    return "", []


def _stamp(item):
    try:
        t = datetime.fromisoformat(item.get("published_at_utc") or item.get("seen_at_utc") or "")
        return t if t.tzinfo else None
    except (ValueError, TypeError):
        return None


def _revision(title):
    return _has(r"revision|revises?|correct(?:ion|s|ed)|follow[- ]up|정정|수정 발표|후속|추가 발표", title)


@lru_cache(maxsize=2048)
def _signature(title):
    title = re.sub(r"\s*[-|–—]\s*(?:Reuters|AP|Bloomberg|연합뉴스)\s*$", "", title, flags=re.I)
    norm = " ".join(re.findall(r"\w+|!=|[<>=~]+", title.casefold()))
    guard = re.findall(r"\d+|[<>=!~]+|강화|완화|인하|인상|tighten|eas|cut|rais", norm)
    return norm, guard, _names(title, INDUSTRY)


@lru_cache(maxsize=2048)
def _event_key(title, summary, provider):
    """관심 목록과 점수에 무관한 공개 속성으로 사건을 식별한다."""
    text = (title + " " + summary).strip()
    key, _ = market({"title": title}, text, ())
    if provider == "bis" and _has(EXPORT, text) and _has(THEMES[CHIP], text) and not _has(PREVIEW, title):
        key = "export_control"
    if not key:
        return ""
    if key == "fomc":
        try:
            action, size = fed_move(text, allow_missing_size=True)
            key += "/" + action + (f"/{size}" if size is not None else "")
        except Insufficient:
            if _has(r"\b(?:cuts?|lower|raise|hikes?|hold)\b|인상|인하|동결", text):
                return ""
    else:
        names = sorted(_names(text, INDUSTRY))
        if key == "earnings" and not names:
            return ""
        if key == "export_control":
            products = sorted(set(re.findall(r"\b(?:H20|H200|H100|A100|MI308|MI325X|MI350)\b", text.upper())))
            if _has(r"remote.access|원격\s*(?:접속|접근)", text):
                products.append("remote")
            if _has(r"manufacturing equipment|제조\s*장비", text):
                products.append("equipment")
            if _has(r"\beas(?:es?|ing)|lift|relax|완화|해제", text):
                products.append("ease")
            names += products
            if not names:
                return ""
        key += "/" + ",".join(names)
    return key + ("/revision" if _revision(title) else "")


def _key(item):
    return _event_key(item["title"], item.get("summary") or "", item.get("provider") or "")


@lru_cache(maxsize=2048)
def _url(raw):
    try:
        p = urlsplit(raw)
        return p.netloc.lower(), p.path.rstrip("/"), tuple(
            arg for arg in p.query.split("&") if arg and not arg.startswith(("utm_", "fbclid=", "gclid="))
        )
    except ValueError:
        return None


def same_event(a, b):
    """발송과 트렌드의 공통 사건 경계. 다른 시각·정정·방향은 분리한다."""
    ta, tb = _stamp(a), _stamp(b)
    if ta and tb and abs((ta - tb).total_seconds()) > 86400:
        return False
    if _revision(a["title"]) != _revision(b["title"]):
        return False
    ka, kb = _key(a), _key(b)
    if ka and kb and ta and tb:
        if ka.startswith("fomc") and kb.startswith("fomc"):
            # 같은 날의 짧은 속보와 후속 보도. 명시된 방향·폭이 다르면 합치지 않는다.
            return all(x == y for x, y in zip(ka.split("/"), kb.split("/")))
        return ka == kb
    if a.get("url") and b.get("url"):
        left = _url(a["url"])
        if left and left == _url(b["url"]):
            return True
    s1, g1, companies1 = _signature(a["title"])
    s2, g2, companies2 = _signature(b["title"])
    if not s1 or not s2 or g1 != g2 or companies1 != companies2:
        return False
    if s1 == s2:
        return True
    provider = a.get("publisher") or a.get("source")
    same_publisher = provider and provider == (b.get("publisher") or b.get("source"))
    return similarity(s1, s2) >= (0.9 if same_publisher else 0.86)


def _exposure(t, event, labels, text):
    if event == "fomc":
        return {
            "TSLA": "할부금리 변화가 자동차 구매자의 월 납입액과 수요에 영향을 줄 수 있습니다.",
            "AAPL": "소비자 할부 부담 변화가 기기 교체 수요에 이어질 수 있습니다.",
            "NVDA": "고객사의 자금 조달 비용 변화가 서버 투자 계획에 영향을 줄 수 있습니다.",
            "AMD": "기업의 서버 투자 여건과 PC 교체 수요가 달라질 수 있습니다.",
            "MSFT": "자금 조달 환경이 기업의 클라우드 지출에 영향을 줄 수 있습니다.",
        }.get(t, "차입 구조에 따라 자금 조달 비용이 달라질 수 있습니다.")
    if t in ("NVDA", "AMD") and CHIP in labels and event != "earnings":
        if event == "export_control":
            return "수출 허가 대상 제품이 겹칠 경우 출하 일정에 영향이 가능합니다. 적용 품목 확인이 필요합니다."
        if _has(BUILD, text):
            return "서버용 칩 수요가 늘 가능성이 있습니다. 공급 계약은 확인되지 않았습니다."
    if t == "MSFT" and _has(BUILD, text):
        return "클라우드 투자 경쟁이 확대될 수 있습니다. 해당 사업 참여 여부는 미확인입니다."
    if t == "TSLA" and EV in labels and _has(r"전기차 시장|전기차 보조금|리튬 가격|ev (?:market|subsid)|lithium price", text):
        return "전기차 수요나 배터리 조달 비용의 변화를 확인해야 합니다."
    return ""


def analyze(item, tickers=(), sectors=(), *, keywords=(), now=None, corroborated=False):
    if not editorial(item):
        return None
    title, text = item["title"], article_text(item)
    labels = classify(item)
    tracked = list(dict.fromkeys(t.upper() for t in tickers))
    explicit = _names(text, tracked)
    event, _ = market(item, text, tracked)
    if item.get("provider") == "bis" and _has(EXPORT, text) and _has(THEMES[CHIP], text) and not _has(PREVIEW, title):
        event = "export_control"
    if event == "export_control":
        labels = list(dict.fromkeys([CHIP, *labels]))[:3]
    if event == "fomc":
        labels = list(dict.fromkeys([FIN, *labels]))[:3]
    if event:
        kind, effect, breadth = {
            "earnings": ("실적", 22, 15),
            "fomc": ("금리", 25, 20),
            "export_control": ("반도체 수출 규제", 25, 20),
        }[event]
    elif _has(BREACH, text):
        kind, effect, breadth = "보안", 22, 18
    elif _has(OUTAGE, text) or item.get("provider") == "openai_status":
        resolved = _has(r"\b(?:resolved|restored)\b|복구 완료|정상화", text)
        kind = "장애"
        effect, breadth = (6, 3) if resolved else (22, 20) if _has(r"\bAPIs?\b|대규모|전면|전체|widespread", text) else (15, 10)
    elif _has(r"pricing|요금|price", text) and _has(r"change|increase|rais|reduc|cut|인상|인하|변경", text):
        kind, effect, breadth = "요금·한도", 18, 14
    elif _has(BUILD, text):
        kind, effect, breadth = "설비 투자", 20, 16
    elif _has(WHEAT, text):
        kind, effect, breadth = "원자재 가격", 19, 16
    elif _has(r"출시|신제품|공개|launch|unveil", text):
        kind, effect, breadth = "공개·출시", 10, 5
    else:
        kind, effect, breadth = "관련 소식", 0, 0
    if kind == "장애" and not labels:
        labels = [SW]
    paths = paths_for(text, labels, kind)
    todo = paths[0]["indicator"] if paths else "추가 공시와 실제 적용 범위를 확인하세요."
    links = {}
    for ticker in tracked:
        point = _exposure(ticker, event, labels, text)
        if ticker in explicit:
            links[ticker] = "직접 언급 · " + (point or (paths[0]["reason"] if paths else "회사의 원문 공시를 확인하세요."))
        elif point and (event != "export_control" or not _names(text, INDUSTRY)):
            links[ticker] = "간접 경로 · " + point
    interests = set(sectors)
    sector_hit = interests.intersection(labels)
    words = matches(text, keywords)
    broad = event in ("fomc", "export_control")
    low_quality = _has(PREVIEW + r"|주가.{0,5}(급락|급등|하락|상승)|\b(?:stock|shares?) (?:rise|fall|jump|drop|surge|sink)", title)
    related = bool(links or sector_hit or words or broad) and not low_quality
    relation = ("종목 직접 언급" if explicit else "주요 정책" if broad else "종목 간접 경로" if links
                else "관심 섹터" if sector_hit else "관심어 일치" if words else "관심 범위 밖")
    stamp = _stamp(item) if item.get("published_at_utc") else None
    age = ((now or datetime.now(UTC)) - stamp).total_seconds() / 3600 if stamp else -1
    fresh = 0 if age < 0 else 10 if age <= 2 else 7 if age <= 6 else 3
    official = bool(item.get("official"))
    factors = [
        (relation if related else "관련 근거 부족", 25 if related else 0),
        (kind + " · 기업 영향", effect),
        ("시장 파급 · " + ("산업 전반" if breadth >= 16 else "일부 사업" if breadth else "범위 미확인"), breadth),
        ("공식 출처", 15) if official else ("일반 보도", 8),
        ("최신성 · " + ("발행 시각 미확인" if not fresh else "2시간 이내" if fresh == 10 else "6시간 이내" if fresh == 7 else "6시간 초과"), fresh),
        ("복수 출처 확인" if corroborated else "독립 보도 미확인", 5 if corroborated else 0),
    ]
    return dict(item, fact=item.get("summary_ko") or title, sectors=labels, paths=paths, links=links,
                related=related, tickers=explicit, mentioned=_names(text, list(dict.fromkeys([*INDUSTRY, *tracked]))),
                kind=kind, score=sum(v for _, v in factors),
                reasons=[f"{k} {v}점" for k, v in factors], todo=todo,
                evidence_scope="제목과 피드 요약" if item.get("summary") else "제목만 확보",
                event=_key(item) if event else "", market_type=event)


def independent(a, b):
    # 다른 매체가 전재한 같은 제목이나 동일 제공기관을 독립 보도로 세지 않는다.
    left, right = a.get("publisher"), b.get("publisher")
    if not left or not right or left == right:
        return False
    x, y = (_signature(i["title"])[0] for i in (a, b))
    return x != y and similarity(x, y) < 0.94
