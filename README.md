# MARKET LENS AI

글로벌 뉴스와 과거 시장 데이터를 연결하는 **멀티 에이전트 AI 금융 애널리스트**
2026 컴퓨터소프트웨어학과 AI Agent 경진대회 출품작 · 팀 주식야호(이선호, 임동하)

> 뉴스 요약 → 과거 유사 사건 검색 → **코드로** 실제 수익률 계산 → 반대 근거 검증 → 근거가 달린 전망 보고서

---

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

## 빠른 시작

```bash
# 0) Python 3.11~3.13
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 1) 키 설정
cp .env.example .env        # GEMINI_API_KEY, ALPHAVANTAGE_API_KEY, SEC_USER_AGENT 입력

# 2) 데이터 구축 (가격·실적·FOMC·수출 규제 → data/market_lens.db)
python scripts/build_all.py

# 3) 백테스트
python scripts/run_backtest.py

# 4) 데모 캐시 생성 + 오프라인 재생 확인
python scripts/build_demo_cache.py

# 5) 실행
streamlit run app.py
```

환경 점검: `python scripts/doctor.py`
테스트: `pytest -q` (네트워크 없이 합성 데이터 + mock LLM으로 63개 테스트)

### 키 없이 화면부터 보고 싶을 때 (개발용)

```bash
DATA_MODE=synthetic python scripts/build_all.py
DATA_MODE=synthetic LLM_PROVIDER=mock streamlit run app.py
```
화면에 빨간 "합성 데이터" 배너와 노란 "MOCK LLM" 배너가 뜹니다. **실제 시장 데이터가 아니므로 시연에 쓰면 안 됩니다.**
(Windows PowerShell: `$env:DATA_MODE="synthetic"; $env:LLM_PROVIDER="mock"; streamlit run app.py`)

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

## 폴더 구조

```
app.py                  Streamlit 대시보드
config.py               설정(임계값·가중치·경로)
src/data/               수집(prices, edgar, alphavantage, fred, news), T0 캘린더, 사건 DB 구축, 합성 데이터
src/analysis/           이벤트 스터디, 유사 사건 검색, 시장 환경, 백테스트, 데이터 저장소
src/agents/             LangGraph 그래프, 5개 노드, 체크 C1~C9, Fact 레지스트리, 프롬프트
src/llm/client.py       Gemini/OpenAI/mock + SQLite 캐시(데모 모드)
src/report/, src/ui/    차트, HTML 보고서, 화면 조각
scripts/                build_all, run_backtest, build_demo_cache, update_prices, doctor
tests/                  pytest (T0, 이벤트 스터디, 체크, 유사 사건, 파서, 그래프 end-to-end)
```

## 문제 해결

| 증상 | 해결 |
|---|---|
| `YFRateLimitError` | 잠시 후 다시 실행하거나 `.env`에 `TIINGO_API_KEY` 추가 |
| Alpha Vantage `Information: ... 25 requests per day` | 다음 날 다시. 서프라이즈 없이도 실적 사건은 만들어짐(`unknown`) |
| 데모 모드에서 "데모 캐시에 없음" | `python scripts/build_demo_cache.py` 재실행. 가격을 업데이트했거나 모델명을 바꾸면 캐시 키가 달라짐 |
| Gemini 모델 오류 | `.env`의 `LLM_MODEL`을 Google AI Studio에 있는 현재 Flash 모델명으로 변경 |

---

투자 권유가 아닌 정보 제공 목적입니다. 과거 수익률은 미래 수익률을 보장하지 않습니다.
