"""실제 공개 기사만 일반 텍스트로 전달한다. 세션·개인 설정은 읽지 않는다."""

import hashlib
import json
import re
import time
from contextlib import closing
from datetime import datetime
from http.client import HTTPSConnection

from src.alerts.settings import KST, Settings
from src.alerts.sources import is_live
from src.alerts.stock_report import impact_rows, summary_line
from src.analysis.reactions import reaction_for, reaction_text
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
    encoded = text.encode("utf-16-le", errors="replace")
    if len(encoded) <= 2 * limit:
        return text
    return encoded[: 2 * (limit - 1)].decode("utf-16-le", errors="ignore") + "…"


def article_key(url: str) -> str:
    """공개 기사 URL만 식별한다. 종목과 사용자 설정은 포함하지 않는다."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:20]


def _message(lines, links=(), *, article_url=""):
    text = "\n".join(lines)
    # 넉넉하게 UTF-16 단위 4,096개 이내로 제한하고 이모지 중간에서 자르지 않는다.
    encoded = text.encode("utf-16-le", errors="replace")
    if len(encoded) > 8192:
        text = encoded[:8190].decode("utf-16-le", errors="ignore") + "…"
    buttons = [[{"text": label, "url": url}] for label, url in links]
    if article_url:
        buttons.append([{
            "text": "📊 웹 브리핑에서 기사 찾기",
            "url": f"{APP}/?article={article_key(article_url)}",
        }])
    else:
        buttons.append([{"text": "📊 MARKET LENS AI 바로가기", "url": APP}])
    return {
        "text": text,
        "link_preview_options": {"is_disabled": True},
        "reply_markup": {"inline_keyboard": buttons},
    }


WARNING = "과거 관측치이며 이번 결과를 보장하지 않음 · 투자 판단 참고용"


def _report(parts, links, article_url):
    """제목·출처·수치·고지를 먼저 확보하고, 넘치면 덜 중요한 문단부터 뺀다."""
    parts.append((0, "\n" + WARNING))
    lengths = [len(text.encode("utf-16-le", "replace")) // 2 + 1 for _, text in parts]
    total = sum(lengths) - 1
    omitted = set()
    for i in sorted(range(len(parts)), key=lambda i: (parts[i][0], i), reverse=True):
        if total <= 4096:
            break
        omitted.add(i)
        total -= lengths[i]
    return _message(
        [text for i, (_, text) in enumerate(parts) if i not in omitted],
        links,
        article_url=article_url,
    )


def _history(card, ticker, compact):
    # 전송 대상에 한해 읽기 전용 집계. 타 종목·반대 방향·예시 결과로 대체하지 않는다.
    if card.get("kind") not in {"실적", "금리", "반도체 수출 규제"}:
        return ""
    try:
        result = reaction_for(card, ticker)
        lines = reaction_text(result, compact=compact)
    except Exception:
        # 파일 접근 실패 등의 예외 본문에는 로컬 경로가 담길 수 있다.
        return f"{ticker} 과거 반응 조회 실패 · 원문과 조건부 해석만 제공합니다."
    # 5건의 제목·출처와 4건의 단축 통계를 함께 표시할 수 있도록 제한한다.
    if len(lines.encode("utf-16-le", "replace")) > (400 if compact else 1200):
        return f"{ticker} 과거 반응 · 긴 표는 웹에서 확인하세요."
    return "\n".join(_plain(line, 600) for line in lines.splitlines())


def _details(card, stocks, *, compact=False):
    """단건과 아침의 첫 종목 관련 사건에는 동일한 상세 결과를 보인다."""
    out = []
    excerpt = _plain(card.get("summary"), 180)
    summary = _plain(summary_line(card), 140)
    if not compact and summary != _plain(card["title"], 140):
        out.append((3, "핵심 요약 · " + summary))
    if not compact and excerpt and excerpt not in summary:
        out.append((4, "피드 발췌 · " + excerpt))
    paths = card.get("paths") or []
    if paths:
        path = paths[0]
        sectors = " · ".join(card["sectors"][:3])
        heading = _plain(sectors, 55)
        reason = _plain(path["reason"], 80 if compact else 160)
        out.append((2, f"분야 · {heading}"))
        out.append((2, f"경로 · {reason}"))
        if not compact:
            for extra in paths[1:3]:
                out.append((4, _plain(f"{extra['sector']} · {extra['horizon']} · {extra['reason']}", 125)))
    if stocks:
        out.append((2, "• " + _plain(stocks[0][1], 85 if compact else 130)))
        if not compact:
            for _, line in stocks[1:]:
                out.append((4, "• " + _plain(line, 130)))
        history = _history(card, stocks[0][0], compact)
        if history:
            # 반응 요약은 임의로 숫자 중간을 잘라내지 않는다.
            out.append((0, history))
    elif not compact:
        out.append((2, "추적 종목과 연결할 근거가 부족합니다."))
    if paths:
        condition = _plain(path["condition"], 70 if compact else 130)
        indicator = _plain(path["indicator"], 50 if compact else 100)
        out.append((3 if compact else 1, f"변수 · {condition}\n확인 · {indicator}"))
    elif card.get("todo"):
        out.append((3, "확인 · " + _plain(card["todo"], 120)))
    return out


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
    label = "시연용 · " if sample else ""
    header = f"{icon} {label}{level} · {_plain(card['kind'], 28)} · {score}/100"
    title = _plain(card["title"], 125)
    status = ""
    if card.get("provider") == "openai_status":
        # 상태 공지에 포함된 may는 전망을 뜻하지 않는다.
        issue = re.fullmatch(r"(?:OpenAI · )?Some (.+?) may not load in ChatGPT", title, re.I)
        if issue:
            feature = {"private plugin skills": "비공개 플러그인 기능",
                       "conversations": "대화", "files": "파일"}.get(issue[1].lower(), issue[1])
            title = f"ChatGPT에서 일부 {feature} 로딩 오류 가능성"
        match = re.match(r"^Status:\s*(Identified|Investigating|Monitoring|Resolved)\b",
                         _plain(card.get("summary"), 80), re.I)
        if match:
            status = {"identified": "원인 파악", "investigating": "조사 중",
                      "monitoring": "경과 관찰 중", "resolved": "복구 완료"}[match[1].lower()]
    lines = [header, title, ""]
    sectors = _plain(" · ".join(card.get("sectors", [])[:2]), 46)
    if sectors:
        lines.append(sectors)
    stocks = impact_rows(card, settings.holdings, settings.tickers, private=private, limit=5)
    history = ""
    if stocks:
        lines.append(_plain(stocks[0][1], 115))
        labels = {symbol: row.split(" · ")[0] for symbol, row in stocks[1:]}
        others = dict.fromkeys([*card.get("tickers", []), *labels])
        others.pop(stocks[0][0], None)
        if others:
            lines.append(_plain(", ".join(labels.get(t, t) for t in others), 80))
        history = _history(card, stocks[0][0], compact=True)
        if history:
            lines.append(history)
    elif card.get("tickers"):
        lines.append("관련 종목 · " + _plain(", ".join(card["tickers"]), 65))
    else:
        lines.append("직접 연결된 추적 종목 없음")
    paths = card.get("paths") or []
    indicator = (paths[0].get("indicator") if paths else "") or card.get("todo")
    if status:
        lines.append("상태 · " + status)
    elif indicator:
        lines.append("확인 · " + _plain(indicator, 60))
    lines.extend(["", f"{_plain(card['source'], 40)} · {published:%m/%d %H:%M} KST"])
    if any("복수 출처 확인" in reason for reason in card.get("reasons", [])):
        lines[-1] += " · 복수 출처 확인"
    if history:
        lines.append(WARNING)
    payload = _message(lines, [("원문 보기", card["url"])], article_url=card["url"])
    buttons = payload["reply_markup"]["inline_keyboard"]
    buttons[1][0]["text"] = "웹 브리핑"
    payload["reply_markup"]["inline_keyboard"] = [buttons[0] + buttons[1]]
    if title:
        payload["entities"] = [{"type": "bold",
            "offset": len(header.encode("utf-16-le")) // 2 + 1,
            "length": len(title.encode("utf-16-le")) // 2}]
    return payload


def digest(cards, total, related, now, settings=None, *, private=False, partial=False):
    settings = settings or Settings()
    top = cards[:5]
    local = now.astimezone(KST)
    parts = [
        (0, "☀️ MARKET LENS AI | 모닝 브리핑"),
        (0, f"{local:%Y년 %m월 %d일 %H:%M} KST"),
        (0, "전날 21:00 ~ 오늘 08:00 · 발행 시각 기준"),
        (0, f"밤사이 수집 {total}건 · 관심 분야 {related}건 · 주요 뉴스 {len(top)}건"),
    ]
    if partial:
        parts.append((0, "수집 시작 전 기사는 제외된 부분 리포트입니다."))
    if not top:
        parts.append((0, "이번 수집 범위에서 발송 기준을 충족한 뉴스가 없습니다."))
    if not all(is_live(card) for card in top):
        raise ValueError("브리핑에 확인되지 않은 기사가 있습니다.")
    stocks = [
        impact_rows(card, settings.holdings, settings.tickers, private=private, limit=5)
        for card in top
    ]
    # 순위는 유지하고 설정 종목과 연결되는 최상위 사건 한 건만 자세히 다룬다.
    featured = next((i for i, rows in enumerate(stocks) if rows), None)
    links = []
    for i, card in enumerate(top):
        at = datetime.fromisoformat(card["published_at_utc"]).astimezone(KST)
        source = _plain(card["source"], 36)
        parts.append((0, f"\n{i + 1}. {card['score']}점 · {at:%m/%d %H:%M} KST · {source}"))
        parts.append((0, _plain(card["title"], 240)))
        parts.extend(_details(card, stocks[i], compact=i != featured))
        links.append((f"🔗 {i + 1}. {source} 원문", card["url"]))
    today = [
        event
        for event in events()
        if event.day == local.date() and event.starts_at >= local
    ]
    if today:
        calendar = ["\n오늘 남은 미국 경제 발표 · 한국 시간"]
        calendar.extend(
            f"{event.time_label}  {event.title} · 일정 중요도 {event.score}점"
            for event in today[:4]
        )
        parts.append((2, "\n".join(calendar)))
    article_url = top[featured or 0]["url"] if top else ""
    return _report(parts, links, article_url)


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
