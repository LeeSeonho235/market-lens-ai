"""실제 공개 기사만 일반 텍스트로 전달한다. 세션·개인 설정은 읽지 않는다."""

import json
import re
import time
from contextlib import closing
from datetime import datetime
from http.client import HTTPSConnection

from src.alerts.settings import KST
from src.alerts.sources import is_live

APP = "https://market-lens-ai.streamlit.app"
TOKEN = re.compile(r"[0-9]{1,20}:[A-Za-z0-9_-]{20,100}")


def _plain(value, limit):
    # 기사에 들어 있는 태그·링크·방향 제어 문자가 메시지 문맥을 바꾸지 않도록 한다.
    text = re.sub(
        r"<[a-z!/][^>]*>|https?://\S+", " ", str(value or ""), flags=re.IGNORECASE
    )
    text = re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", " ", text)
    text = re.sub(r"\S+@\S+", "[이메일]", TOKEN.sub("[비공개]", text))
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _message(lines, links=()):
    text = "\n".join(lines)
    # 넉넉하게 UTF-16 단위 4,096개 이내로 제한하고 이모지 중간에서 자르지 않는다.
    encoded = text.encode("utf-16-le", errors="replace")
    if len(encoded) > 8192:
        text = encoded[:8190].decode("utf-16-le", errors="ignore") + "…"
    buttons = [[{"text": label, "url": url}] for label, url in links]
    buttons.append([{"text": "📊 MARKET LENS AI 바로가기", "url": APP}])
    return {
        "text": text,
        "link_preview_options": {"is_disabled": True},
        "reply_markup": {"inline_keyboard": buttons},
    }


# 분류에 따른 한국어 설명만 표시한다. 원문에 없는 사건의 결과나 수치를 추정하지 않는다.
IMPACT = {
    "반도체 수출 규제": "반도체 수출 통제 관련 소식입니다. 적용 지역과 예외에 따라 공급 조건이 달라질 수 있습니다.",
    "실적": "기업 실적 발표에 관한 소식입니다. 해당 분기의 매출과 이익을 원문에서 확인하세요.",
    "금리": "미국 연준의 통화정책 관련 소식입니다. 금리 결정과 시행일을 확인하세요.",
    "장애": "서비스 장애 관련 공지입니다. 해당 기능을 사용한다면 복구 상태를 확인하세요.",
    "보안": "보안 관련 공지입니다. 영향 범위와 패치 여부를 확인하세요.",
    "지원 변경": "지원 범위 변경 관련 소식입니다. 구버전 호출이 영향을 받을 수 있습니다.",
    "요금·한도": "요금이나 한도 관련 소식입니다. 적용 요금제별 비용이 달라질 수 있습니다.",
    "공개·출시": "신규 공개 또는 출시 관련 소식입니다. 현재 버전과의 호환성을 확인하세요.",
}


def alert(card):
    if not is_live(card):
        raise ValueError("실제 피드에서 확인된 뉴스만 전송할 수 있습니다.")
    score = card["score"]
    icon, level = next(
        (symbol, name)
        for cut, symbol, name in (
            (90, "🚨", "긴급"),
            (80, "🔔", "중요"),
            (60, "📌", "참고"),
            (0, "📰", "일반"),
        )
        if score >= cut
    )
    published = datetime.fromisoformat(card["published_at_utc"]).astimezone(KST)
    lines = [
        f"{icon} MARKET LENS AI | {level} 뉴스",
        "",
        _plain(card["title"], 320),
        f"중요도 {score}/100 · {_plain(card['kind'], 50)}",
    ]
    if card.get("tickers"):
        lines.append("관련 종목 · " + _plain(", ".join(card["tickers"]), 100))
    if card["kind"] in IMPACT:
        lines.extend(["", "💡 규칙 기반 요약", IMPACT[card["kind"]]])
    if card.get("summary"):
        lines.extend(["", "📰 원문 발췌", _plain(card["summary"], 360)])
    reasons = _plain(" · ".join(card["reasons"]), 400)
    lines.extend(["", "📌 선정 근거 (규칙 기반)", reasons])
    if card.get("project"):
        lines.extend(["", "💻 프로젝트 영향", _plain(card["project"], 280)])
    lines.extend(
        [
            "",
            "🔍 확인할 사항",
            _plain(card["todo"], 180),
            "",
            f"{_plain(card['source'], 100)} · {published:%Y-%m-%d %H:%M} KST",
        ]
    )
    return _message(lines, [("🔗 원문 기사 보기", card["url"])])


def digest(cards, total, related, now):
    top = cards[:5]
    lines = [
        "☀️ MARKET LENS AI | 모닝 브리핑",
        f"{now.astimezone(KST):%Y년 %m월 %d일 %H:%M} KST",
        "",
        f"밤사이 수집 {total}건 · 관심 분야 {related}건 · 주요 뉴스 {len(top)}건",
    ]
    links = []
    for number, card in enumerate(top, start=1):
        if not is_live(card):
            raise ValueError("브리핑에 확인되지 않은 기사가 있습니다.")
        kind = _plain(card["kind"], 36)
        lines.extend(
            ["", f"{number}. {kind} · {card['score']}점", _plain(card["title"], 180)]
        )
        if card.get("project"):
            lines.append("💻 " + _plain(card["project"], 100))
        links.append((f"🔗 {number}. {_plain(card['source'], 36)} 원문", card["url"]))
    return _message(lines, links)


def test_message(now):
    """명시적으로 요청한 연결 테스트. 뉴스 데이터와 분리한다."""
    return _message(
        [
            "✅ MARKET LENS AI | 연결 테스트",
            "텔레그램 메시지를 받을 수 있습니다. 예약 실행 상태는 GitHub Actions에서 확인하세요.",
            f"{now.astimezone(KST):%Y-%m-%d %H:%M} KST",
        ]
    )


def credentials_valid(token, chat_id):
    return bool(
        isinstance(token, str)
        and TOKEN.fullmatch(token)
        and re.fullmatch(r"-?[1-9][0-9]{0,19}", str(chat_id))
    )


# 한 작업이 한 채팅으로 순차 전송한다. 429 대기 시간도 다음 기사에 적용한다.
_next_send = 0.0


def send(payload, token, chat_id):
    """성공 응답만 True. 토큰이 든 URL, 응답 본문, 전송 예외를 기록하지 않는다."""
    global _next_send
    if not credentials_valid(token, chat_id):
        return False
    for attempt in range(3):
        wait = _next_send - time.monotonic()
        if wait > 10:
            return False
        if wait > 0:
            time.sleep(wait)
        connected = False
        delay = 2**attempt
        try:
            # 고정 HTTPS 호스트에만 전송한다. 리다이렉트와 HTTP 요청 로깅을 피한다.
            with closing(HTTPSConnection("api.telegram.org", timeout=8)) as conn:
                conn.set_debuglevel(0)
                conn.connect()
                connected = True
                conn.request(
                    "POST",
                    f"/bot{token}/sendMessage",
                    json.dumps(dict(payload, chat_id=chat_id)).encode(),
                    {"Content-Type": "application/json"},
                )
                response = conn.getresponse()
                data = json.loads(response.read(65536))
            if not isinstance(data, dict):
                return False
            if response.status == 200 and data.get("ok") is True:
                return True
            if data.get("ok") is not False:
                return False
            if response.status == 429:
                params = data.get("parameters", {})
                if not isinstance(params, dict):
                    return False
                retry = params.get("retry_after", delay)
                if type(retry) is not int or retry < 0:
                    return False
                delay = max(delay, min(retry, 86400))
            elif not 500 <= response.status < 600:
                return False
        except Exception:  # noqa: BLE001 — 라이브러리 예외에 요청 경로와 비밀값이 들어갈 수 있다.
            # 요청을 쓴 후 응답이 유실되면 성공 여부가 모호하므로 즉시 재전송하지 않는다.
            if connected:
                return False
        finally:
            _next_send = time.monotonic() + 1
        _next_send = time.monotonic() + delay
    return False
