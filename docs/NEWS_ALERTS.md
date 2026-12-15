# MARKET LENS AI v2.2 · 텔레그램 뉴스 알림 설정

컴퓨터를 끄거나 Streamlit 창을 닫아도 GitHub Actions가 공개 피드를 확인합니다. 기본값은 **자동 실행 꺼짐**입니다. 저장소 관리자가 아래 설정을 마쳐야 알림을 받습니다. 봇 하나와 개인 대화방 한 곳을 기준으로 합니다.

## 1. GitHub에 코드 준비하기

이미 `main`에 v2.2가 있다면 2단계로 이동하세요. 변경 파일 ZIP을 받은 경우 아래 순서로 적용합니다.

1. [저장소](https://github.com/LeeSeonho235/market-lens-ai)에서 `main`의 최근 변경을 확인합니다. 업로드본 기준은 `3a54de9`입니다. 이후에 같은 파일을 수정했다면 변경 내용을 먼저 합칩니다.
2. ZIP을 풀고 상위 폴더 안으로 들어갑니다. GitHub **Code → Add file → Upload files**에서 `app.py`, `README.md`, `docs`, `scripts`, `src`, `tests`를 함께 끌어 놓습니다. ZIP 자체나 이를 감싼 폴더가 들어가지 않게 합니다. 아래 목록과 경로가 같고 기존 DB가 포함되지 않았는지 확인합니다. 새 브랜치 예시로 `news-v2-2`를 선택하고 **Commit changes**를 누릅니다.
3. 같은 브랜치의 저장소 첫 화면에서 **Add file → Create new file**을 누릅니다. 이름에 `.github/workflows/news-alerts.yml`을 입력합니다. 슬래시를 입력할 때 폴더가 만들어집니다. 압축을 푼 같은 경로의 파일을 텍스트 편집기로 열어 내용 전체를 붙여넣고 커밋합니다. 숨김 파일은 Windows 탐색기 **보기 → 표시 → 숨긴 항목**, macOS Finder **⌘ + Shift + .** 으로 표시합니다. 폴더가 이미 있다면 그 안에서 **Upload files**로 YAML 파일만 추가해도 됩니다. 파일 뒤에 `.txt`가 붙지 않게 합니다.
4. **Pull requests → New pull request**에서 대상 `main`과 위 브랜치를 선택하고 아래 16개 파일의 변경을 검토한 뒤 병합합니다. 권한이 없으면 저장소 관리자에게 업로드 또는 병합을 요청합니다. 관리자 검토를 거치기 전에는 Secrets를 넣지 마세요.

권장 커밋 메시지

```text
feat: v2.2 무료 24시간 뉴스 모니터링 및 텔레그램 알림 추가
```

| 구분 | 경로 |
|---|---|
| 수정 | `app.py`, `README.md`, `scripts/check_ui.py` |
| 신규 | `.github/workflows/news-alerts.yml`, `docs/NEWS_ALERTS.md` |
| 신규 · src/alerts/ | `__init__.py`, `__main__.py`, `settings.py`, `sources.py`, `ranking.py`, `monitor.py`, `telegram.py` |
| 신규 · tests/ | `test_alert_monitor.py`, `test_alert_ranking.py`, `test_alert_sources.py`, `test_alert_telegram.py` |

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
| `TELEGRAM_CHAT_ID` | 본인의 대화방 번호 |
| `NEWS_SETTINGS` | 선택 사항. 아래 JSON을 수정해 넣습니다. 생략하면 기본값을 씁니다. |
| `SEC_USER_AGENT` | SEC 직접 조회 시 권장합니다. `MarketLensAI 이름 연락용이메일` 형식으로 영문 이름 또는 조직명과 본인이 관리하는 실제 이메일을 한 줄로 입력하세요. 이 연락처는 SEC에만 전달됩니다. |

3. [Actions → Market Lens News](https://github.com/LeeSeonho235/market-lens-ai/actions/workflows/news-alerts.yml)에서 **Run workflow → main → dry-run → Run workflow**를 선택합니다. 실제 공개 피드를 평가하며 메시지 전송과 이력 저장을 모두 생략합니다. 이때 알림 대상이 0건이어도 정상입니다.
4. 휴대폰으로 **연결 테스트를 한 번 받고 싶을 때만** 같은 메뉴에서 `test`를 선택합니다. 연결 확인 메시지 한 건을 보내며 실제 뉴스는 수집하지 않습니다. 이 모드는 예약을 꺼도 직접 실행할 수 있습니다.
5. 자동 실행에 동의하면 **Settings → Secrets and variables → Actions → Variables → New repository variable**에서 `NEWS_ENABLED`를 만들고 값에 `true`를 입력합니다. 일반 변수에는 토큰을 저장하지 마세요.
6. 예약은 `main`에서 매시 03·13·23·33·43·53분에 실행되도록 설정했습니다. 첫 예약을 기다리지 않고 시작하려면 `monitor`를 수동 실행합니다. 최초 정규 실행은 시작 시각만 기록합니다. 이후 발행된 기사부터 조건을 만족하면 실제 전송합니다.
7. **Actions → Market Lens News → 최근 실행 → Summary**에서 KST 시각, 출처별 수집 건수와 실패, 관련 사건, 알림 대상 및 전송 성공 수를 봅니다. 다음 예약 실행의 이벤트가 **schedule**인지 확인하세요. 녹색 표시는 실행 성공을 뜻하며, 전송 성공 건수는 별도로 표시됩니다.

**예약 여부 확인**은 [예약 실행 목록](https://github.com/LeeSeonho235/market-lens-ai/actions/workflows/news-alerts.yml?query=event%3Aschedule)에서 합니다. `NEWS_ENABLED=true` 상태에서 `main`의 워크플로 파일을 변경하면 `push`로 수집 점검만 실행합니다. 이때 텔레그램 인증정보를 전달하지 않고 이력도 바꾸지 않습니다. 이후 **schedule**로 시작한 `monitor`가 완료되고 수집 건수가 표시돼야 예약 수집이 확인됩니다. 직전 정규 실행 이력이 복원되면 지난 시간도 표시합니다. 30분 이상이면 실행 간격을 확인하라는 문구가 나옵니다.

**중지와 재개**는 `NEWS_ENABLED` 값을 `false`와 `true`로 바꿉니다. 이미 진행 중인 실행은 Actions에서 직접 취소합니다. 수동 테스트까지 막으려면 워크플로 화면의 **… → Disable workflow**를 사용합니다. 다시 켤 때는 **Enable workflow**와 변수 값을 모두 확인하세요.

## 5. 관심 분야와 알림 강도 바꾸기

`NEWS_SETTINGS`에 아래 JSON 전체 또는 바꿀 항목만 넣습니다. 예를 들어 `{"minimum":85,"morning":true}`는 85점부터 받고 아침 요약을 켭니다. 변경 사항은 다음 실행부터 적용됩니다. 목록을 지정하면 그 항목의 기본 목록 전체가 교체됩니다. GitHub는 저장한 Secret을 다시 보여주지 않으므로 본인만 볼 수 있는 곳에 설정 사본을 보관하세요.

```json
{
  "tickers": ["NVDA", "TSLA", "AAPL", "MSFT", "AMD"],
  "keywords": ["Gemini", "OpenAI", "Python", "Pandas", "Streamlit", "LangGraph", "AI Agent", "머신러닝", "반도체", "금리", "환율"],
  "exclude": [],
  "minimum": 80,
  "urgent_only": false,
  "daily_limit": 10,
  "quiet_start": 23,
  "quiet_end": 7,
  "morning": false
}
```

- `tickers`는 종목 기호입니다. 기본 5개는 회사명과 한글 별칭도 인식합니다. 추가 종목은 제목에서 해당 기호를 찾습니다. 회사명도 원하면 `keywords`에 추가하세요. 설정으로 수집 출처가 늘어나지는 않습니다.
- `keywords`는 기술과 관심 주제, `exclude`는 우선 제외할 단어입니다. 목록마다 50개까지, 단어당 1~60자입니다. 명시한 버전이나 호출 위치가 저장소에 연결되면 관심 목록 밖의 기술도 후보가 됩니다.
- `minimum`은 0~100 정수입니다. `urgent_only`가 참이면 최소 90점입니다. `daily_limit`은 한국 시간 자정에 초기화하는 일반 알림 한도(0~100건)입니다. 긴급과 브리핑은 별도이며 한 번에 개별 기사 최대 3건을 보냅니다.
- `quiet_start`와 `quiet_end`는 한국 시간(Asia/Seoul) 0~23 정수입니다. 기본은 23시부터 다음 날 07시 직전까지 긴급만 받습니다. 두 값을 같게 하면 야간 제한이 해제됩니다. 제한이 풀려도 6시간이 지난 기사는 개별 전송하지 않습니다.
- `morning`을 켜면 오전 8시부터 9시 전까지 첫 성공 시 1회 브리핑합니다. 전날 23시~당일 08시 발행분 중 수집한 고유 URL 수, 관련 사건 수와 브리핑 시점의 기준을 충족한 상위 5건을 보냅니다. 개별 알림으로 받은 기사도 요약에 포함될 수 있습니다. 중단이나 출처 장애 시 실제 확보한 범위만 집계합니다. 오전 8시 이후 처음 시작하면 다음 날부터 적용됩니다.

공개 Streamlit 앱의 **더보기 → 설정**은 안내와 실행 내역 링크만 제공합니다. 앱 프로필과 업로드 ZIP은 Actions와 동기화하지 않습니다. Actions는 `main`의 공개 소스와 `requirements-lock.txt`만으로 사용 흔적과 버전 조건을 대조합니다. 예를 들어 Pandas의 고정 버전과 `read_csv` 호출 후보를 확인합니다. 실제 배포 서버의 설치 버전이나 해당 코드의 실행 여부는 별도 확인이 필요합니다.

## 6. 수집·선별 방식과 운영 한계

| 기준 | 최대 | 판단 근거 |
|---|---:|---|
| 관련성 | 25 | 관심 종목·주제 또는 저장소 관련 근거가 있어야 후보에 포함 |
| 영향 | 25 | 정책 결정, 실적, 기술 변경 유형과 프로젝트 영향 범위·호출 근거 |
| 심각성 | 20 | 긴급 보안, 장애, 금리 결정과 수출 통제 등에 높은 점수 |
| 출처 | 15 | 공식 자료 15, 일반 보도 8 |
| 최신성 | 10 | 2시간 이내 10, 6시간 이내 7, 이후 3 |
| 복수 출처 | 5 | 같은 사건의 발행 주체와 제목이 모두 다를 때 부여 |

90점 이상 긴급, 80~89점 중요, 60~79점 참고, 그 밖은 일반입니다. 광고와 추측, 단순 시세 보도를 규칙으로 걸러냅니다. 한국어 설명은 분류별 문구이며, 영문 원문 발췌와 구분합니다. 자동 번역이나 투자 판단을 수행하지 않습니다. 출처의 실제 독립성이나 모든 후속 보도를 완벽하게 판별할 수는 없습니다.

- 금융은 [연준 통화정책](https://www.federalreserve.gov/feeds/feeds.htm), [미 연방관보 BIS](https://www.federalregister.gov/developers/documentation/api/v1), [SEC EDGAR](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)의 5개 기업별 최신 8-K Item 2.02, NVIDIA Newsroom, AMD IR, [Sky News Business](https://news.sky.com/info/rss)를 사용합니다. SEC에는 등록한 `SEC_USER_AGENT`를 보냅니다. 비어 있거나 한 줄의 출력 가능한 ASCII 250자 이내가 아니면 프로젝트 주소로 식별합니다. 요청 간격은 최소 0.25초이며 시간 초과, 연결 오류, 일부 5xx 응답에만 한 번 더 시도합니다. HTTP 403·429에서는 해당 공급자의 추가 호출을 중단합니다.
- SEC 직접 수집에 실패하거나 호출을 보류한 종목만 [Quotelinks](https://www.quotelinks.com/api/sec-fundamentals/)에서 8-K 최근 20건 중 실적 발표 항목을 확인합니다. 종목과 회사 식별번호(CIK), 공시 번호 형식, 접수 시각, SEC 원문 주소를 검사하고 출처를 구분합니다. 일반 보도 점수를 적용하며 원문 링크가 같으면 한 번만 처리합니다. 요청 간격은 최소 0.65초입니다. 정규 실행에서 예비 조회에 성공하면 이력이 유지되는 동안 해당 종목의 예비 조회를 한 시간 쉽니다. SEC 직접 조회는 매번 진행합니다.
- 예비 출처는 [개인 비상업적 이용 전용](https://www.quotelinks.com/tos.html)입니다. 데이터 재배포는 금지됩니다. API 응답 전문은 저장하지 않습니다. 하루 한 번 갱신돼 새 공시가 늦게 반영될 수 있습니다. 최초 접수 시각 기준 6시간을 넘긴 공시는 개별 알림에서 빠집니다.
- 기술은 Google Blog, Python Insider, OpenAI Status, GitHub의 LangGraph·Streamlit·Google Gen AI·OpenAI Python·Pandas 최신 릴리스와 검토된 pip 보안 공지 최근 30건입니다. [GitHub REST API](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)는 정규 실행 기준 시간당 36회로 비인증 IP당 60회 한도 이내지만 공유 IP와 수동 실행의 영향이 있습니다. 403·429 발생 시 해당 API의 남은 요청을 중단합니다.
- 공개 제목·발행 시각·링크와 일부 짧은 요약만 다룹니다. 원문 페이지를 따라가거나 명령·HTML을 실행하지 않습니다. 개인 열람 용도로 사용하고 출처별 이용 조건을 준수하세요. 출처와 시간대가 검증되지 않은 자료, 가상 예시와 시연 제목은 제외합니다. 모든 뉴스, 모든 종목의 공시나 모든 보안 공지를 포괄하지 않습니다.
- GitHub Actions는 `main`에서 10분 간격으로 예약합니다. 6분 제한과 동시 실행 방지를 적용합니다. [GitHub 예약 정책](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)에 따라 혼잡할 때 지연 또는 누락될 수 있고, 공개 저장소 활동이 60일간 없으면 자동으로 비활성화될 수 있습니다. 정확한 시각이나 무중단 운영을 보장하지 않습니다.
- [Actions Cache](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching)에는 공개 피드 메타데이터(최근 12시간, 최대 1,500건), 전송 지문(24시간), 시각·횟수만 남깁니다. 저장소 커밋을 만들지 않습니다. 캐시는 다른 읽기 권한자도 접근할 수 있으므로 토큰·대화방·개인 설정과 ZIP은 넣지 않습니다. 실행별 캐시는 기본적으로 7일 넘게 접근하지 않거나 용량이 부족하면 삭제될 수 있습니다. 캐시가 없거나 손상됐거나 6시간 이상 중단되면 첫 실행처럼 시작합니다. 이때 이전 알림 한도가 초기화되거나 일부 기사가 누락될 수 있습니다.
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
