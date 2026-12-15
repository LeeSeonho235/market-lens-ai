# MARKET LENS AI

글로벌 뉴스와 과거 시장 데이터를 연결하는 **멀티 에이전트 AI 금융 애널리스트**
2026 컴퓨터소프트웨어학과 AI Agent 경진대회 출품작 · 팀 주식야호(이선호, 임동하)

> 뉴스 요약 → 과거 유사 사건 검색 → **코드로** 실제 수익률 계산 → 반대 근거 검증 → 근거가 달린 전망 보고서

---

뉴스 한 건이 **내 프로젝트에 미치는 영향**과 **과거 유사 사건의 시장 반응**을 함께 살핀다. 기술 공지는 소스의 선언, 버전, 호출 근거로 확인한다. 금융 분석은 미국 반도체 수출 규제, FOMC 금리 결정, 기업 실적 발표만 지원한다.

![대시보드](docs/SCREENSHOTS/overview-1440.png)

## v2.2 · 휴대폰 뉴스 알림

[텔레그램 설치와 GitHub Actions 설정](docs/NEWS_ALERTS.md)에서 별도 예약 작업을 켤 수 있다. 기본값은 꺼짐이다. 켜면 앱을 닫아도 10분 간격으로 공개 피드를 확인하고 80점 이상을 알린다. 유료 모델을 호출하지 않으며 앱 프로필과 ZIP은 전송하지 않는다. [최근 실행 내역](https://github.com/LeeSeonho235/market-lens-ai/actions/workflows/news-alerts.yml)에서 수집·전송 결과를 확인한다.

## 먼저 실행하기

1. Python 3.12를 설치한다. GitHub에서 **Code → Download ZIP**을 눌러 압축을 모두 풀거나, `git clone https://github.com/LeeSeonho235/market-lens-ai.git`으로 내려받는다. 기존 복사본이 있다면 작업을 저장한 뒤 `main` 브랜치에서 `git pull --ff-only origin main`을 실행한다.
2. Windows에서는 `run.bat`, macOS에서는 `run.command`를 실행한다. 실행 권한이 없다면 폴더 안의 터미널에서 `bash run.command`를 실행한다. 최초 설치에는 인터넷과 충분한 디스크 공간이 필요하다.
3. 터미널에 URL이 표시되면 [로컬 화면](http://127.0.0.1:8501)을 연다. 종료는 터미널에서 Ctrl+C다. 포트가 사용 중이면 실행 파일 뒤에 `--port 8510`을 붙이고 같은 포트로 접속한다.
4. **시연실**에서 개인화 비교부터 오류 복구까지 진행한다. 시작 스크립트는 임시 DB와 모의 응답을 사용한다. 설치를 마친 환경에서는 API 키와 외부 네트워크 없이 실행된다.

### 수동 설치와 검사

```bash
python -m venv .venv
# macOS 또는 Linux
source .venv/bin/activate
# Windows PowerShell에서는 위 활성화 명령 대신 .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-lock.txt
python -m pip check
python scripts/offline_demo.py --check
python scripts/offline_demo.py
```

고정 목록은 직접 의존성을 고정한다. `requirements.txt`는 호환 범위를 나타낸다. Python 3.12 Linux에서 검증했다. SOCKS 프록시 환경에서 SDK가 socksio를 요구할 때만 같은 환경에 `python -m pip install socksio`를 실행한다.

## 처음 살펴볼 화면

|화면|확인할 내용|
|---|---|
|개요|시연 또는 신규 수집, 개인 관련성, 우선 확인, 영향 후보 프로젝트, 연결 가능한 사건과 관심 종목의 최근 수정종가|
|테크 브리핑|8개 필터, 관련 보도, 원문, 위험과 기회, 읽음·관심 없음, 금융 연결 및 보류 사유|
|프로젝트 영향|ZIP을 올리거나 현재 앱을 검사한다. 공지를 고르고 해당 패키지의 범위, 호출 위치, 배포 점검 목록을 확인한다.|
|금융 분석|분석 설정, 기존 시나리오 6종, 직접 기사 입력, 유사 사건, CAR, 반론, HTML 다운로드와 과거 사건 탐색|
|에이전트 모니터|실제로 실행된 노드와 도구, 지연, 분기, 재검색·재작성, API 및 캐시 기록|
|백테스트|동일 표본으로 비교한 적중률과 신뢰구간, 사건별 비교표|
|시연실 · 설정|추가 시연 6종, 프로필과 실행 모드, 그래프와 검증 규칙|

## 선택 사항인 라이브 사용

프로젝트를 혼자 사용하는 로컬 환경에서 `.env.example`을 참고해 `.env`에 공급자와 모델, 해당 키를 설정한다. 키는 Git에 포함하지 않는다. `python -m streamlit run app.py --server.address 127.0.0.1` 실행 후 설정에서 라이브를 고른다. 테크 브리핑의 공개 피드 조회는 유료 모델 키 없이도 가능하다. 데모 전용 시작 스크립트는 라이브 전환을 잠근다.

- 앱 안의 피드 수집은 사용자가 시작하거나 연결 중 자동 갱신을 켰을 때만 진행한다. 공급자별 수동 5분, 자동 10분 간격이다. 실패·빈 응답에는 마지막 성공분을 유지한다. ‘신규 수집’은 이번 세션의 마지막 갱신과 직전 캐시의 기사 차이다.
- 선택한 P0·P1 심층 분석 및 금융 분석은 모델 API 비용이 발생할 수 있다. 공개 기사만 입력한다. `LLM_TIMEOUT_SECONDS` 기본값은 개별 요청당 12초다. 입력·출력 100만 토큰당 USD 단가를 `LLM_INPUT_USD_PER_MILLION`과 `LLM_OUTPUT_USD_PER_MILLION`에 설정하면 추정 비용을 표시한다. 공급자 청구서와 다를 수 있다.
- `data/.local/`은 개인 설정, 피드백, 피드와 일반 앱의 작업 DB를 담는다. 해당 폴더, `.env`, 프롬프트·기사·API 응답이 들어 있는 실사용 DB를 배포하지 않는다. `scripts/build_all.py`, `scripts/update_prices.py`, `scripts/build_demo_cache.py`는 데이터를 변경하거나 유료 호출을 할 수 있으므로 시연을 위해 실행할 필요가 없다.

## 검증과 해석

`python -m pytest -q`로 회귀 검사를 실행한다. `python scripts/run_backtest.py`는 로컬 결과 CSV를 생성한다. CSV가 없으면 제공 DB로 계산한 [배포 스냅샷](docs/backtest_snapshot.csv)을 표시한다. 가격이나 사건을 바꾼 후에는 재계산한다.

CAR은 종목과 SPY의 일별 수익률 차이를 거래일별로 합한 값이다. 가격 등락률, 투자 수익률과 구분해야 한다. 이 앱은 투자 참고용이며 과거 사례가 미래 성과를 보장하지 않는다.

[시연 순서](docs/DEMO_SCRIPT.md) · [구조](docs/ARCHITECTURE.md) · [검증](docs/VERIFICATION.md) · [제약](docs/KNOWN_LIMITATIONS.md) · [출처](docs/SOURCES.md) · [변경 기록](CHANGELOG.md) · [RGDD](docs/RGDD.md)


## 핵심 아이디어

| 기존 AI 챗봇 | MARKET LENS AI |
|---|---|
| LLM이 숫자를 직접 씀(환각 위험) | **모든 숫자는 코드가 계산**하고, LLM은 `[F3]` 같은 Fact ID로만 인용 |
| 검증 없음 | **검증 에이전트(악마의 변호인)**: 결정론적 체크 C1~C9 + LLM 반론 → 자동 재작성 |
| "그럴듯한" 전망 | 과거 유사 사건의 **SPY 대비 누적 초과수익률(CAR)** 기저율 + 신뢰도 라벨 |
| 성능 주장만 | **LLM을 뺀 정량 코어 백테스트**를 기준 모델 3개와 비교해 그대로 공개 |

## 5개 에이전트 (LangGraph)

```
뉴스 입력 → ① 뉴스 수집·분석(LLM) → ② 과거 사건 분석(코드) → ③ 전망 분석(LLM) → ④ 검증·악마의 변호인
                                         ↑  재검색(C8·C9)                  ↑ 재작성(C1~C7, 최대 2회)  │
                                         └──────────────────────────────────┴──────────────────────────┘
                                                                                     통과 → ⑤ 보고서 생성
```

| 체크 | 내용 |
|---|---|
| C1 | 원시 숫자(자리표시자·날짜·제품명 H20/8-K·S&P 500·"1·5·20거래일" 제외) |
| C2 | 존재하지 않는 F/S ID 인용 |
| C3 | 근거 ID 없는 요인·시나리오 |
| C4 | 신뢰도 과장(코드 라벨보다 높음) |
| C5 | 기저율과 반대 방향인데 근거 없음 |
| C6 | 겹침 비율 높은데 언급 없음 |
| C7 | 반례가 있는데 언급 없음 |
| C8 | 미래 정보(질의 시점 이후 사건) 포함 |
| C9 | 표본 부족(n<5) |

---

## 데이터 출처와 주의점

| 데이터 | 출처 | 비고 |
|---|---|---|
| 주가(수정종가) | yfinance → 실패 시 Tiingo(키) → Stooq | 한 번 받아 `data/processed/prices.csv`로 고정. 이후 네트워크 불필요 |
| 실적 발표 시각 | SEC EDGAR 8-K Item 2.02 | `SEC_USER_AGENT` 필수. acceptanceDateTime을 동부 시각으로 해석(자동 점검 포함) |
| EPS 서프라이즈 | Alpha Vantage `EARNINGS` | 무료 키 하루 25회 → 종목당 1회만 호출 후 `data/raw/`에 저장 |
| 기준금리 변경 | FRED `DFEDTARU` | 변경일=발효일(보통 발표 다음 날) → 직전 거래일을 발표일로 보정, 2020-03 긴급 결정은 수동 보정 |
| 시장 환경 | FRED `DFF`, `DGS10`, `VIXCLS` | |
| 수출 규제 | `data/events/export_controls.csv` (수작업) | **`verified=TRUE` 행만 사용**. 각 행에 1차/2차 출처 URL |
| 최근 뉴스 | GDELT DOC 2.0, Alpha Vantage `NEWS_SENTIMENT` | 기사 본문은 저장하지 않음(제목·요약·URL만). GDELT는 최근 약 3개월만 검색 |

- 수출 규제 CSV의 2020년 3건은 `verified=FALSE`(날짜·URL 미확인)라 기본 제외됩니다. 확인 후 `TRUE`로 바꾸세요.
- `session=unknown`(발표 시각 미상)이면 T0=발표일입니다. **2026-11-16 규칙은 발표 시각을 확인해 장 마감 후였다면 `session=post`로 바꾸세요(T0=11/17).**

## 계산 정의

- `AR_t = r_종목,t − r_SPY,t`, `CAR(k) = Σ AR_{T0..T0+k−1}`, k ∈ {1, 5, 20}
- T0: 장 시작 전/장중 발표 → 당일, 장 마감 후·휴장일 → 다음 거래일
- 질의 시점에 끝나지 않은 수익률 구간은 지움(전망·백테스트 모두 미래 정보 차단)
- 신뢰도: n<5 `참고용`, n<15 또는 90% CI가 0 포함 `낮음`, 그 외 상승비율 ≥60%/≤40%면 `보통`. `높음`은 쓰지 않음
- 유사 사건: 주 속성(수출 규제 방향 / FOMC 인상·인하 / EPS beat·miss)은 L0~L2에서 하드 필터, L3에서만 해제(이때 신뢰도는 강제로 `참고용`)

---

## 시연 시나리오 (`data/scenarios.json`)

| # | 시나리오 | 보여줄 장면 |
|---|---|---|
| ① | NVDA × 2026-11-16 원격 접속 수출 규제 | 메인 흐름, 기저율 표, 유사 사건, 사후 확인 |
| ② | 같은 사건 + 오류 주입 | 검증 에이전트가 C1·C3을 잡고 **재작성** |
| ③ | MSFT × 같은 사건 | 직접 표본 0건 → **검색 범위 자동 확장(L0→L2)** |
| ④ | NVDA × 2026-01-13 H200 완화 | 반대 방향 사건, 표본 부족 → L3·참고용 |
| ⑤ | 가장 최근 FOMC × NVDA | SPY 원수익률 병기(베타 효과 설명) |
| ⑥ | AAPL 가장 최근 실적 | EPS 서프라이즈 기반 유사 사건 |
