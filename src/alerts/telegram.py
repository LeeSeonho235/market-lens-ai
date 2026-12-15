"""실제 공개 기사만 일반 텍스트로 전달한다. 세션·개인 설정은 읽지 않는다."""

import json
import re
import time
from contextlib import closing
from datetime import datetime
from http.client import HTTPSConnection

from src.alerts.settings import KST, Settings
from src.alerts.sources import is_live
from src.alerts.stock_report import impact_lines, summary_line
from src.economic_calendar import events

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


def _stock_lines(card, settings, private, limit):
    items = impact_lines(
        card, settings.holdings, settings.tickers, private=private, limit=limit
    )
    return ["• " + _plain(line, 119) for line in items]


def alert(card, settings=None, *, private=False, sample=False):
    if not is_live(card):
        raise ValueError("실제 피드에서 확인된 뉴스만 전송할 수 있습니다.")
    settings = settings or Settings()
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
        ("시연용 샘플 · " if sample else "") + f"{icon} MARKET LENS AI | {level} 뉴스",
        "",
        _plain(card["title"], 320),
        f"중요도 {score}/100 · {_plain(card['kind'], 50)}",
    ]
    if card.get("tickers"):
        lines.append("관련 종목 · " + _plain(", ".join(card["tickers"]), 100))
    lines.extend(["", "핵심 요약", _plain(summary_line(card), 160)])
    findings = _stock_lines(card, settings, private, 5)
    if findings:
        lines.extend(["", "종목별 영향 · 조건부 분석", *findings])
    else:
        lines.append("추적 종목과 연결할 직접 근거가 부족합니다.")
    if card.get("summary"):
        excerpt = _plain(card["summary"], 360)
        if excerpt and excerpt not in summary_line(card):
            lines.extend(["", "📰 원문 발췌", excerpt])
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
    lines.append("출처 기반 규칙 분석 · 투자 판단을 위한 참고 자료입니다.")
    return _message(lines, [("🔗 원문 기사 보기", card["url"])])


def digest(cards, total, related, now, settings=None, *, private=False, partial=False):
    settings = settings or Settings()
    top = cards[:5]
    local = now.astimezone(KST)
    lines = [
        "☀️ MARKET LENS AI | 모닝 브리핑",
        f"{local:%Y년 %m월 %d일 %H:%M} KST",
        "전날 21:00 ~ 오늘 08:00 · 발행 시각 기준",
        f"밤사이 수집 {total}건 · 관심 분야 {related}건 · 주요 뉴스 {len(top)}건",
    ]
    if partial:
        lines.append("수집 시작 전 기사는 제외된 부분 리포트입니다.")
    # 공식 일정표는 네트워크 없이 읽는다. 미래 일정은 발표 결과와 구분한다.
    today = [
        event
        for event in events()
        if event.day == local.date() and event.starts_at >= local
    ]
    if today:
        lines.extend(["", "오늘 남은 미국 경제 발표 · 한국 시간"])
        for event in today[:4]:
            lines.append(f"{event.time_label}  {event.title} · {event.score}점")
    if not top:
        lines.extend(["", "이번 수집 범위에서 발송 기준을 충족한 뉴스가 없습니다."])
    links = []
    for number, card in enumerate(top, start=1):
        if not is_live(card):
            raise ValueError("브리핑에 확인되지 않은 기사가 있습니다.")
        at = datetime.fromisoformat(card["published_at_utc"]).astimezone(KST)
        lines.extend(
            [
                "",
                f"{number}. {_plain(card['kind'], 25)} · {card['score']}점  |  {at:%H:%M} · {_plain(card['source'], 30)}",
                _plain(card["title"], 133),
                _plain(summary_line(card), 104),
            ]
        )
        excerpt = _plain(card.get("summary"), 93)
        if (
            excerpt
            and excerpt != _plain(card["title"], 93)
            and excerpt not in lines[-1]
        ):
            lines.append("원문 발췌 · " + excerpt)
        findings = _stock_lines(card, settings, private, 5 if len(top) <= 2 else 3)
        if findings:
            lines.extend(findings)
        elif card.get("project"):
            lines.append("프로젝트 영향 · " + _plain(card["project"], 85))
        else:
            lines.append("종목 영향을 판단할 근거가 부족합니다.")
        links.append((f"🔗 {number}. {_plain(card['source'], 36)} 원문", card["url"]))
    lines.extend(
        ["", "종목별 영향은 규칙 기반 시나리오입니다. 원문에서 발표 내용을 확인하세요."]
    )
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
