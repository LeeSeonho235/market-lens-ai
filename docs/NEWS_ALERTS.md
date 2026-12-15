# MARKET LENS AI v2.4 · 섹터 브리핑, 실제 주가 반응과 텔레그램

## 1. 변경 파일 적용과 확인

기준 코드는 [main의 a8c1a06](https://github.com/LeeSeonho235/market-lens-ai/tree/a8c1a0638dc20fd58aea480008ebddb1f0f8509c)입니다. 워크플로와 알림 설정을 그대로 사용합니다. 별도 API 키나 스케줄러가 필요하지 않습니다.

1. 깨끗한 작업 복사본에 패치를 적용하거나 변경 파일 ZIP을 풀고 삭제 목록을 반영합니다. 둘 중 한 방식만 사용합니다. 이후 팀원의 변경이 있으면 차이를 먼저 검토합니다. 사용자 DB, 운영 환경과 캐시는 덮어쓰지 않습니다.
2. 기존 Python 3.12 환경에서 `python -m pytest -q`와 `python -m streamlit run app.py`를 실행합니다. **캘린더**에서 2026년 12월 10일을 누르면 두 발표를 볼 수 있습니다. 90점 필터를 적용하면 FOMC만 남습니다.
3. **캘린더 → 내 종목 리포트 미리보기**에서 종목과 가상 기사를 선택합니다. 예시 뉴스에서 금리 인상·인하 가정을 바꾸면 같은 종목의 설명이 어떻게 달라지는지 확인할 수 있습니다. 화면에서 텔레그램으로 보내지 않습니다.
4. 공개 웹에서 편집하는 종목과 관심 분야는 Actions에 자동 반영되지 않습니다. 웹과 단체방 설정은 분리됩니다. 5절은 관리자가 향후 별도로 설정을 검토할 때 참고할 내용입니다. 기존 연결을 유지한다면 봇·채팅방 등록 절차를 반복할 필요가 없습니다.
5. 배포 후에는 **Actions → Market Lens News**의 `dry-run`으로 수집 결과를 확인할 수 있습니다. `test`는 연결 문구 한 건, `sample`은 가장 관련성 높은 수집 기사 한 건을 **실제로** 보낼 수 있습니다. 정규 발송 여부는 `monitor`의 알림 대상·전송 성공·브리핑 수로 판단합니다. 자동 발송에는 `NEWS_ENABLED=true`가 필요합니다.

### 일정과 중요도

- 2026년 12월 16일 기준 미국 주요 발표 140건을 한국 시각으로 수록했습니다. [연준 회의 일정](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm), [2027년 변경 공지](https://www.federalreserve.gov/newsevents/pressreleases/monetary20261112a.htm), [BLS 2026](https://www.bls.gov/schedule/2026/home.htm)·[2027](https://www.bls.gov/schedule/2027/home.htm), [BEA](https://www.bea.gov/news/schedule)를 참고했습니다. 미국 동부의 서머타임을 적용하며 발표가 한국에서 다음 날이면 다음 날짜에 표시합니다.
- FOMC 90, CPI 88, PCE 86, 고용보고서 85점은 앱에서 정한 우선순위입니다. 시장 변동 확률이나 출처 기관의 평가를 뜻하지 않습니다. 아래 6절의 뉴스 알림 점수는 기사별로 따로 계산합니다. 캘린더 자체는 발표 직전 알림을 보내지 않습니다.
- 2027년 금리 결정 시각은 예상치입니다. GDP·PCE는 2026년 12월 23일 발표분만 수록했습니다. 라이브에서 **BLS 갱신**을 누르면 지원하는 통계 5종을 해당 세션에 반영하며, 실패 시 내장 일정과 기준일을 보여줍니다. 연준·BEA와 텔레그램의 오늘 일정은 내장 자료를 사용합니다. 일정 변경과 수록 기간 연장 시 `src/economic_calendar.py`의 기준일과 표를 검토하세요.

### 리포트 해석과 공개 범위

- 한 봇이 한 대화방에 공통 설정 하나를 적용합니다. 단체방에서는 보유·관심 구분을 지우고 종목명을 표시합니다. 공유해도 되는 종목만 넣으세요. 개인 대화에서는 두 범주를 표시합니다. 계좌 수량이나 평단을 입력할 필요가 없습니다.
- 기사 제목과 일부 피드 요약에서 확인한 정보, 섹터 영향 경로, 종목별 조건부 해석, 반대 조건과 지표를 구분합니다. 기업이나 공급 관계를 확인할 수 없으면 추적 종목과의 연결을 생략합니다. 기사 전문을 요약하는 모델이나 주가 예측 모델은 호출하지 않습니다.
- 단건은 연결된 대표 종목의 1·5·20거래일 실제 누적수익률 중앙값과 표본 수, 5일 상승 건수 및 최근 사례를 표시합니다. 아침에는 조건을 통과한 상위 5건 중 종목과 연결된 가장 중요한 한 건을 같은 방식으로 다루고 나머지는 5일만 요약합니다. 제목, 출처, 수치와 주의 문구를 먼저 보존하고 긴 메시지는 보조 문단부터 줄입니다.
- 비교 대상은 실제 가격이 있는 같은 종목·사건·방향의 전체 집단입니다. FOMC는 금리 변동 폭까지 확인합니다. 실적은 예상 대비 실제 EPS 등락 정보, 수출 규제는 적용 기업·품목 및 방향이 있어야 합니다. 비교 근거가 없거나 상충하면 보류합니다. 가격 DB는 읽기 전용입니다. 이력 조회에 실패해도 기사의 제목·요약과 원문 링크가 유지됩니다.
- 사건 직전 수정종가에서 첫 반응 거래일을 포함한 1·5·20거래일 종료 수정종가까지의 누적수익률입니다. 현재 사건, 미래·미완성 구간, 가격 결측과 같은 종목의 다른 사건이 겹친 구간은 기간별로 제외합니다. 5건 미만에는 중앙값과 상승 비율을 표시하지 않습니다. 과거 관측치는 인과관계나 향후 주가 방향을 보장하지 않습니다.
- 원문 버튼에는 검증된 출처 링크를 사용합니다. 웹 기사 찾기 버튼에는 공개 기사 주소의 해시 일부만 넣습니다. 웹과 Actions의 캐시 및 수집 시각이 다르므로 웹에서 해당 기사를 찾지 못할 수 있습니다. 이때는 원문 버튼을 이용하세요.
- 해석 참고 자료는 [연준 통화정책 전달 경로](https://www.federalreserve.gov/monetarypolicy/monetary-policy-what-are-its-goals-how-does-it-work.htm), [테슬라 연차 보고서](https://www.sec.gov/Archives/edgar/data/1318605/000162828026003952/tsla-20251231.htm), [엔비디아 연차 보고서](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm)입니다.

## 2. 휴대폰에 텔레그램 설치 및 봇 만들기

1. [공식 앱 안내](https://telegram.org/apps)에서 Android 또는 iPhone용 Telegram을 설치합니다. 휴대폰 번호로 로그인하고 알림 권한을 허용합니다.
2. Telegram에서 인증 표시가 있는 [@BotFather](https://t.me/BotFather)를 열고 **Start**를 누릅니다. `/newbot`을 보낸 뒤 표시 이름과 `bot`으로 끝나는 고유한 사용자 이름을 정합니다.
3. BotFather가 발급한 **HTTP API Token**을 비밀번호처럼 관리합니다. 아래의 개인 PC 입력창과 GitHub Secrets에만 사용합니다. 채팅, 이슈, 소스코드, 검색창, 웹 주소나 스크린샷에 넣지 마세요.
4. 생성한 봇의 대화방을 열고 **Start**를 누릅니다. 본인이 만든 봇에만 보낼 임의의 확인 문구를 정합니다. 토큰이나 개인정보를 문구로 사용하지 마세요.

## 3. 개인 Chat ID 확인하기

새로 만든 전용 봇을 사용합니다. Python 3.12가 설치된 본인 PC에서 아래 코드를 메모장에 복사해 `chat_id.py`로 저장합니다. 파일 자체에는 비밀값을 쓰지 않습니다. 파일이 있는 폴더의 터미널에서 Windows는 `py chat_id.py`, macOS는 `python3 chat_id.py`를 실행하세요. 공유 화면이나 Actions에서는 실행하지 않습니다.

```python
import getpass
import json
import secrets
import sys
from http.client import HTTPSConnection

if not sys.stdin.isatty() or not sys.stdout.isatty():
    raise SystemExit("개인 PC의 대화형 터미널에서 실행하세요.")
code = secrets.token_hex(5)
print("휴대폰에서 만든 봇에 다음 문구만 보내세요.", code)
token = getpass.getpass("보낸 다음 여기에 Bot Token을 붙여넣고 Enter (화면에 숨김) > ").strip()
try:
    conn = HTTPSConnection("api.telegram.org", timeout=12)
    conn.request("GET", "/bot" + token + "/getUpdates")
    updates = json.loads(conn.getresponse().read())["result"]
    conn.close()
    chats = [u.get("message", {}) for u in updates]
    ids = {m["chat"]["id"] for m in chats
           if m.get("text") == code and m["chat"]["type"] == "private"}
    if len(ids) == 1:
        print("내 Chat ID", ids.pop())
    else:
        print("확인 문구를 찾지 못했습니다. 다시 실행해 새 문구를 보내세요.")
except Exception:
    print("토큰, 인터넷 연결, 다른 봇 프로그램의 사용 여부를 확인하세요.")
```

명령을 실행할 때마다 새 확인 문구가 나옵니다. 해당 문구의 대화방 번호만 본인 화면에 표시합니다. 번호를 등록한 뒤 터미널을 닫습니다. 전용 봇으로 진행하고, 다른 서비스에서 쓰던 봇의 웹훅을 임의로 삭제하지 마세요.

## 4. GitHub에 등록하고 테스트하기

1. 저장소 **Settings → Actions → General**에서 Actions가 허용돼 있는지 확인합니다. GitHub의 공식 checkout, setup-python, cache 작업만 사용합니다. 워크플로의 저장소 권한은 `contents: read`입니다.
2. [Settings → Secrets and variables → Actions](https://github.com/LeeSeonho235/market-lens-ai/settings/secrets/actions)에서 **Secrets → New repository secret**을 누릅니다. 이름과 값을 하나씩 등록합니다. 따옴표나 앞뒤 공백을 붙이지 않습니다.

| 이름 | 넣을 값 |
|---|---|
| `TELEGRAM_BOT_TOKEN` | BotFather가 발급한 토큰 |
| `TELEGRAM_CHAT_ID` | 수신할 개인 또는 단체 대화방 번호(단체방은 음수 부호 유지) |
| `NEWS_SETTINGS` | 선택 사항. 아래 JSON을 수정해 넣습니다. 생략하면 기본값을 씁니다. |
| `SEC_USER_AGENT` | SEC 직접 조회 시 권장합니다. `MarketLensAI 이름 연락용이메일` 형식으로 영문 이름 또는 조직명과 본인이 관리하는 실제 이메일을 한 줄로 입력하세요. 이 연락처는 SEC에만 전달됩니다. |

3. [Actions → Market Lens News](https://github.com/LeeSeonho235/market-lens-ai/actions/workflows/news-alerts.yml)에서 **Run workflow → main → dry-run → Run workflow**를 선택합니다. 실제 공개 피드를 평가하며 메시지 전송과 이력 저장을 모두 생략합니다. 이때 알림 대상이 0건이어도 정상입니다.
4. 휴대폰으로 **연결 테스트를 한 번 받고 싶을 때만** 같은 메뉴에서 `test`를 선택합니다. 연결 확인 메시지 한 건을 보내며 실제 뉴스는 수집하지 않습니다. 이 모드는 예약을 꺼도 직접 실행할 수 있습니다.
5. 자동 실행에 동의하면 **Settings → Secrets and variables → Actions → Variables → New repository variable**에서 `NEWS_ENABLED`를 만들고 값에 `true`를 입력합니다. 일반 변수에는 토큰을 저장하지 마세요.
6. 예약은 `main`에서 매시 03·13·23·33·43·53분에 실행되도록 설정했습니다. 첫 예약을 기다리지 않고 시작하려면 `monitor`를 수동 실행합니다. 최초 정규 실행은 시작 시각만 기록합니다. 이후 발행된 기사부터 조건을 만족하면 실제 전송합니다.
7. **Actions → Market Lens News → 최근 실행 → Summary**에서 KST 시각, 출처별 수집 건수와 실패, 관련 사건, 알림 대상 및 전송 성공 수를 봅니다. GitHub 자체 예약은 **schedule**, API와 화면에서 요청한 실행은 **workflow_dispatch**로 기록됩니다. 외부 예약을 쓰는 경우 여러 monitor의 시작 시각과 외부 서비스의 호출 기록을 함께 대조하세요. 녹색 표시는 실행 성공을 뜻하며, 전송 성공 건수는 별도로 표시됩니다.

**GitHub 자체 예약 여부 확인**은 [예약 실행 목록](https://github.com/LeeSeonho235/market-lens-ai/actions/workflows/news-alerts.yml?query=event%3Aschedule)에서 합니다. `NEWS_ENABLED=true` 상태에서 `main`의 워크플로 파일을 변경하면 `push`로 수집 점검만 실행합니다. 이때 텔레그램 인증정보를 전달하지 않고 이력도 바꾸지 않습니다. 이후 **schedule**로 시작한 `monitor`가 완료되고 수집 건수가 표시돼야 예약 수집이 확인됩니다. 직전 정규 실행 이력이 복원되면 지난 시간도 표시합니다. 30분 이상이면 실행 간격을 확인하라는 문구가 나옵니다.

**중지와 재개**는 `NEWS_ENABLED` 값을 `false`와 `true`로 바꿉니다. 이미 진행 중인 실행은 Actions에서 직접 취소합니다. 수동 테스트까지 막으려면 워크플로 화면의 **… → Disable workflow**를 사용합니다. 다시 켤 때는 **Enable workflow**와 변수 값을 모두 확인하세요.

## 5. 관심 분야와 알림 강도 바꾸기

`NEWS_SETTINGS`에 아래 JSON 전체 또는 바꿀 항목만 넣습니다. 예를 들어 `{"minimum":85,"morning":true}`는 85점부터 받고 아침 요약을 켭니다. 변경 사항은 다음 실행부터 적용됩니다. 목록을 지정하면 그 항목의 기본 목록 전체가 교체됩니다. GitHub는 저장한 Secret을 다시 보여주지 않으므로 본인만 볼 수 있는 곳에 설정 사본을 보관하세요.

```json
{
  "holdings": [],
  "tickers": ["NVDA", "TSLA", "AAPL", "MSFT", "AMD"],
  "sectors": [],
  "keywords": ["AI", "Gemini", "OpenAI", "반도체", "금리", "환율"],
  "exclude": [],
  "minimum": 80,
  "urgent_only": false,
  "daily_limit": 10,
  "quiet_start": 23,
  "quiet_end": 7,
  "morning": false
}
```

- `holdings`는 보유 종목(기본 빈 목록), `tickers`는 관심 종목입니다. 예를 들어 `{"tickers":["TSLA"],"holdings":[],"minimum":80,"morning":true}`로 모의 시험할 수 있습니다. 종목 기호를 각각 최대 50개 지정할 수 있습니다. 기본 5개 종목은 회사명과 한글 별칭도 인식합니다. 설정으로 수집 출처가 늘어나지는 않습니다.
- `sectors`에는 관심 섹터명(예: `["식품·음료","사이버보안"]`), `keywords`에는 관심 키워드, `exclude`에는 우선 제외할 단어를 지정합니다. 목록마다 50개까지, 단어당 1~60자입니다. 관심 종목이 직접 언급되지 않은 중요 거시 발표도 평가할 수 있습니다.
- `minimum`은 0~100 정수입니다. `urgent_only`가 참이면 최소 90점입니다. `daily_limit`은 한국 시간 자정에 초기화하는 일반 알림 한도(0~100건)입니다. 긴급과 브리핑은 별도이며 한 번에 개별 기사 최대 3건을 보냅니다.
- `quiet_start`와 `quiet_end`는 한국 시간(Asia/Seoul) 0~23 정수입니다. 기본은 23시부터 다음 날 07시 직전까지 긴급만 받습니다. 두 값을 같게 하면 야간 제한이 해제됩니다. 제한이 풀려도 6시간이 지난 기사는 개별 전송하지 않습니다.
- `morning`을 켜면 오전 8시부터 9시 전까지 첫 성공 시 1회 브리핑합니다. 전날 21시부터 당일 08시 직전까지의 발행분 중 수집한 고유 URL 수, 관련 사건 수와 브리핑 시점의 기준을 충족한 상위 5건을 보냅니다. 당일 남은 주요 발표가 있으면 함께 표시합니다. 개별 알림으로 받은 기사도 요약에 포함될 수 있습니다. 상세 기사에는 최대 5종목, 요약 기사에는 대표 종목 한 개의 영향 경로를 설명합니다. 중단이나 출처 장애 시 실제 확보한 범위만 집계합니다. 오전 8시 이후 처음 시작하면 다음 날부터 적용됩니다.

공개 Streamlit 앱의 관심 목록, 기사 저장소와 읽음·숨김 기록은 Actions의 설정 및 알림 이력과 분리됩니다. 단건과 아침 메시지 모두 웹과 같은 섹터 분석 및 과거 반응 집계 함수를 사용합니다.

## 6. 수집·선별 방식과 운영 한계

| 기준 | 최대 | 판단 근거 |
|---|---:|---|
| 관련성 | 25 | 관심 종목·분야·키워드와의 관련성 또는 주요 거시 발표 |
| 산업·기업 영향 | 25 | 매출·원가·수요·투자·규제로 전달되는 경로와 사건 유형 |
| 시장 파급력 | 20 | 경제 전반의 정책 결정과 대규모 서비스 장애 등 |
| 출처 | 15 | 공식 자료 15, 일반 보도 8 |
| 최신성 | 10 | 2시간 이내 10, 6시간 이내 7, 이후 3 |
| 복수 출처 | 5 | 다른 발행 주체의 기사가 동일·유사 제목 전재가 아닌 경우 부여 |

90점 이상 긴급, 80~89점 중요, 60~79점 참고, 그 밖은 일반입니다. 광고와 추측, 단순 시세 보도를 규칙으로 걸러냅니다. 한국어 설명은 분류별 문구이며, 영문 원문 발췌와 구분합니다. 자동 번역이나 투자 판단을 수행하지 않습니다. 출처의 실제 독립성이나 모든 후속 보도를 완벽하게 판별할 수는 없습니다.

- 금융은 [연준 통화정책](https://www.federalreserve.gov/feeds/feeds.htm), [미 연방관보 BIS](https://www.federalregister.gov/developers/documentation/api/v1), [SEC EDGAR](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)의 5개 기업별 최신 8-K Item 2.02, NVIDIA Newsroom, AMD IR, [Sky News Business](https://news.sky.com/info/rss)를 사용합니다. SEC에는 등록한 `SEC_USER_AGENT`를 보냅니다. 비어 있거나 한 줄의 출력 가능한 ASCII 250자 이내가 아니면 공개 저장소 주소로 식별합니다. 요청 간격은 최소 0.25초이며 시간 초과, 연결 오류, 일부 5xx 응답에만 한 번 더 시도합니다. HTTP 403·429에서는 해당 공급자의 추가 호출을 중단합니다.
- SEC 직접 수집에 실패하거나 호출을 보류한 종목만 [Quotelinks](https://www.quotelinks.com/api/sec-fundamentals/)에서 8-K 최근 20건 중 실적 발표 항목을 확인합니다. 종목과 회사 식별번호(CIK), 공시 번호 형식, 접수 시각, SEC 원문 주소를 검사하고 출처를 구분합니다. 일반 보도 점수를 적용하며 원문 링크가 같으면 한 번만 처리합니다. 요청 간격은 최소 0.65초입니다. 정규 실행에서 예비 조회에 성공하면 이력이 유지되는 동안 해당 종목의 예비 조회를 한 시간 쉽니다. SEC 직접 조회는 매번 진행합니다.
- 예비 출처는 [개인 비상업적 이용 전용](https://www.quotelinks.com/tos.html)입니다. 데이터 재배포는 금지됩니다. API 응답 전문은 저장하지 않습니다. 하루 한 번 갱신돼 새 공시가 늦게 반영될 수 있습니다. 최초 접수 시각 기준 6시간을 넘긴 공시는 개별 알림에서 빠집니다.
- 기술·산업은 Google Blog, OpenAI Status, 검토된 GitHub 보안 공지와 [공식 기관 피드](FEEDS.md)를 활용합니다. 일반 패키지 배포와 사용법은 제외합니다. 출처에 포함된 모든 기사가 발송 대상인 것은 아닙니다. 공시 및 기술 피드의 403·429 오류는 수집 로그에서 확인합니다.
- 원문 전체를 저장하지 않습니다. 연준의 최근 공식 FOMC 성명을 보완할 때만 허용된 HTTPS 경로의 결정 구절을 제한적으로 읽습니다. 리디렉션을 따르지 않으며 판단 근거가 부족하면 금리 방향을 추정하지 않습니다. 그 밖의 피드 본문에 포함된 외부 링크나 명령은 실행하지 않습니다. 출처와 발행 시각이 검증되지 않은 자료, 가상 예시와 시연 제목은 제외합니다.
- GitHub Actions는 `main`에서 10분 간격으로 예약합니다. 6분 제한과 동시 실행 방지를 적용합니다. [GitHub 예약 정책](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)에 따라 혼잡할 때 지연 또는 누락될 수 있고, 공개 저장소 활동이 60일간 없으면 자동으로 비활성화될 수 있습니다. 정확한 시각이나 무중단 운영을 보장하지 않습니다.
- [Actions Cache](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching)에는 공개 피드 메타데이터(최근 12시간, 최대 1,500건), 전송 지문(24시간), 시각·횟수만 남깁니다. 저장소 커밋을 만들지 않습니다. 캐시는 다른 읽기 권한자도 접근할 수 있으므로 토큰·대화방·개인 설정은 넣지 않습니다. 실행별 캐시는 기본적으로 7일 넘게 접근하지 않거나 용량이 부족하면 삭제될 수 있습니다. 캐시가 없거나 손상됐거나 6시간 이상 중단되면 첫 실행처럼 시작합니다. 이때 이전 알림 한도가 초기화되거나 일부 기사가 누락될 수 있습니다.
- [Telegram 전송](https://core.telegram.org/bots/faq)은 채팅당 최소 1초 간격입니다. 연결 실패와 명확한 일시 오류에만 총 3회까지 시도합니다. 성공 응답을 받은 건만 기록합니다. 응답 유실, 강제 종료, 캐시 저장 장애 시 다음 실행에서 중복될 수 있습니다.
- **월 0원 예상 조건**은 [공개 저장소의 표준 GitHub 호스팅 Linux 실행기](https://docs.github.com/en/billing/concepts/product-billing/github-actions), 저장소 전체 캐시 기본 무료 한도 10GB 이내, 일반 Telegram Bot API와 무료 피드입니다. 월 30일에 최대 약 4,320회 예약합니다. 비공개 전환이나 유료 실행기·캐시 증설 시 과금 가능하므로 Billing에서 한도와 사용량을 확인하세요. 예약 작업은 LLM, 유료 뉴스 API, 별도 서버나 유료 DB를 쓰지 않습니다. 기존 Streamlit 라이브 분석 비용은 별도입니다.

## 7. 문제가 생기면

| 증상 | 확인할 사항 |
|---|---|
| 워크플로가 없음 | 기본 브랜치가 `main`인지, `.github/workflows/news-alerts.yml`이 병합됐는지, Actions가 허용됐는지 확인 |
| Skipped 또는 자동 실행 없음 | `NEWS_ENABLED`가 **Variables**에 `true`로 등록됐는지 확인. 비활성화된 경우 Enable workflow 실행. 예약 목록이 비어 있으면 기본 브랜치와 GitHub Actions 서비스 상태를 확인. 수동 monitor로 한 번 수집할 수 있음 |
| SEC 항목의 HTTP 403·429 | 접근 거절 또는 호출 제한. SEC용 연락처와 다음 실행 결과 확인. 보류는 같은 공급자의 나머지 요청을 보내지 않았다는 뜻 |
| SEC 0 또는 Quotelinks 0 | 조회한 범위에 8-K Item 2.02가 없음. 재조회 대기는 최근 예비 조회에 성공해 다시 요청하지 않은 상태 |
| 설정 오류 | JSON의 큰따옴표, 소문자 true/false, 마지막 쉼표, 정수 범위 확인. 선택 Secret을 삭제하면 기본값 복원 |
| 연결 실패 | 봇을 시작했는지, 봇 차단 여부, 두 Secret의 이름·공백·번호 확인. 토큰이 유출됐으면 BotFather의 `/revoke`로 폐기하고 새 토큰 등록 |
| 성공인데 알림 없음 | 최초 실행, 수집 시각, 최소 점수, 제외 단어, 야간·개수 제한과 중복 여부 확인. 필요하면 `test`로 연결만 점검 |
| 일부 수집 실패 | Summary의 출처명 확인. 호출 한도라면 연속 수동 실행을 피하고 다음 예약을 기다림. 전부 실패하면 작업이 실패로 표시됨 |
| 매번 기준 시각 재설정 | Restore/Save history 단계의 경고와 캐시 용량 확인. 이전 실행의 캐시가 복원돼야 전송 가능 |
| GitHub 403 | 저장소 쓰기 권한과 워크플로 파일 수정 권한을 관리자에게 확인. 강제 push 금지 |

개발자 점검은 저장소에서 Python 3.12와 `requirements-lock.txt`를 설치한 뒤 `python -m src.alerts`로 수행합니다. 기본 동작은 무료 공개 피드 조회만 하는 dry-run입니다. `python -m pytest -q`는 모의 전송, 캐시 복원, 원본 DB 해시와 Gemini 시나리오 6개를 검사합니다.
