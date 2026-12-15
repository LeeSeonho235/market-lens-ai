"""연준 공식 성명의 금리 결정 구절만 읽는다. 본문 저장, 모델 호출, 링크 탐색 없음."""
from datetime import datetime
from functools import lru_cache
from html.parser import HTMLParser
import re
import time

import requests

_URL = re.compile(
    r"https://www\.federalreserve\.gov/newsevents/pressreleases/monetary([0-9]{8})a\.htm"
)
_DECISION = re.compile(
    r"\bthe Committee decided to "
    r"(?:(?:lower|raise) the target range for the federal funds rate by "
    r"(?:[123]/4|1/2|[0-9]{1,3}(?:\.[0-9]{1,2})?) (?:percentage points?|basis points?)"
    r"|maintain the target range for the federal funds rate)"
    r"(?= (?:to|at) [0-9])", re.I
)
_MAX_BYTES = 512_000


def statement_date(url):
    match = _URL.fullmatch(url or "")
    if match:
        try:
            return datetime.strptime(match[1], "%Y%m%d").date()
        except ValueError:
            pass
    return None


class _Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.active = False
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template", "noscript"}:
            self.skip += 1
        if tag == "p" and not self.skip:
            self.active = True
            self.text.append("\x00")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "template", "noscript"}:
            self.skip = max(0, self.skip - 1)
        if tag == "p":
            self.active = False

    def handle_data(self, data):
        if self.active and not self.skip:
            self.text.append(data)


def extract_decision(html: str) -> str:
    parser = _Paragraphs()
    parser.feed(html)
    parser.close()
    found = set()
    for paragraph in "".join(parser.text).split("\x00"):
        text = " ".join(paragraph.split())
        for match in _DECISION.finditer(text):
            found.add(match[0])
    return found.pop() if len(found) == 1 else ""


@lru_cache(maxsize=32)
def _read(url, cache_slot):
    # 1시간 슬롯 캐시. 단일 프로세스에서 웹 세션이 거듭 읽는 경우를 줄인다.
    deadline = time.monotonic() + 6
    try:
        with requests.get(
            url, timeout=(2, 3), stream=True, allow_redirects=False,
            headers={"User-Agent": "MarketLensAI/2.4", "Accept": "text/html"},
        ) as response:
            if response.status_code != 200 or response.url != url:
                return ""
            if response.headers.get("Content-Type", "").split(";")[0].strip().lower() != "text/html":
                return ""
            content = bytearray()
            for chunk in response.iter_content(8192):
                if len(content) + len(chunk) > _MAX_BYTES or time.monotonic() > deadline:
                    return ""
                content.extend(chunk)
        return extract_decision(content.decode("utf-8"))
    except (requests.RequestException, ValueError, AssertionError):
        return ""


def decision_summary(url: str) -> str:
    """리디렉션은 같은 호스트도 거부한다. 불확실한 경우 피드 제목만 사용한다."""
    return _read(url, int(time.time()) // 3600) if statement_date(url) else ""
