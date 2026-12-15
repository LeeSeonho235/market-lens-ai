# v1 변경·검증 기록 보관본

당시의 기준 파일과 검증 결과를 보존한 기록이다. 현재 실행 절차는 [v2.4 안내](../README.md)를 참조한다.

## 기준과 범위

GitHub에서 내려받은 원본 `market-lens-ai-main (1).zip`의 ZIP 주석이 사용자가 확인한 `aaebd6b510d6148f71cd4f596428ec8414976342`와 일치했다. 압축을 푼 72개 파일 각각을 원본과 바이트 단위로 대조했다. 로컬 기준 커밋은 `7311f66`이다. GitHub 이력과 연결되지 않은 새 저장소라 커밋 ID가 다르다.

| 단계 | 결과 |
|---|---|
| 저장소 조사 | 원본의 5개 에이전트와 DB, 가격, 프롬프트, 검사 규칙, README와 TODO를 확인했다. 주가 24,032행, 실적 220건, 금리 변경 32건, 규제 13건, 사건별 종목 반응 445행이다. 원본 LLM 캐시는 0건이다. |
| 비교 | RetryFix에는 수정 6개·추가 7개가 있다. 패치의 5개 변경 구간과 ZIP의 결과가 모두 일치한다. DB와 가격 파일은 동일하다. 첨부 백테스트 결과 CSV 2개는 가져오지 않고 직접 계산했다. |
| 공개 자료 조사 | [구현 사례와 라이선스, 실제 서비스 응답](SOURCES.md)을 정리했다. |
| P0 | `fix/llm-retry`에서 호출 한도와 미검증 전망 저장 문제를 수정했다. `fix/market-evidence`에서 동일 발표일·동일 비교 표본을 적용했다. `feat/tech-briefing`에서 개인화와 오프라인 시연 기능을 연결했다. 브랜치를 순차적으로 분기했다. |
| P1 | 읽음·관심 없음 처리를 구현했다. |
| P2 | 앱 종료 후 수집, 장기 학습, 다중 사용자, 알림과 별도 모바일 앱은 제외했다. |

## 데이터 흐름

```text
고정된 공개 피드  →  공급자별 마지막 성공 캐시  →  URL·제목 중복 제거
                                                    ↓
로컬 프로필 대조 → 개인 영향 분류와 근거 → TOP 5 · 전체 피드
                                                    ├─ 선택한 P0·P1만 한국어 심층 분석
                                                    └─ 지원 사건과 대상 종목 확인
                                                          ↓
뉴스 분류 → 과거 표본과 Fact ID → 조건부 전망 → 검증 → 보고서
             ↑ 재검색              ↑ 재작성      └─ 미해결이면 발행 보류
```

- 프로필과 피드백은 `data/.local/briefing.sqlite3`에 유지한다. 피드 수집은 공급자별 독립 실행이다. 실패나 빈 응답으로 저장 내용을 지우지 않는다. GDELT 포착 시각, 발표 시각, 앱 수집 시각을 구별한다.
- 금융 분석은 실제 발표를 뒷받침하는 표현과 종목이 있는 실적·FOMC·미국 반도체 수출 규제에 한한다. 라이브 연결에는 발표일과 사용자의 원문 확인이 필요하다. 뉴스 분류가 일치하지 않거나 주 속성이 없거나 동일 방향의 표본이 부족하면 브리핑의 전망을 보류한다. 기존 시연 ④는 L3 참고용 표본을 계속 보여 준다.
- 종목 수익률과 SPY 수익률은 구간 시작 전 종가와 마지막 종가로 계산한다. CAR은 종목 수익률과 SPY 수익률의 **일별 차이 합**이다.

## 실행 결과

Python 3.12.14, `requirements-lock.txt` 버전 기준이다. `google-genai 3.9.0`, `openai 3.68.0`, `streamlit 1.68.0`, `langgraph 1.3.3`을 사용했다.

| 검사 | 관측 결과 |
|---|---|
| 원본 `python -m pytest -q` | 63개 통과 |
| 원본 오류 주입 및 모의 429 | C1·C3 직후 4회 호출, sleep 인자 10·20·40·60초. 총 130초는 대기 요청의 합이다. 실제 장애의 원인은 확정할 수 없다. |
| 수정 후 같은 429 | 1회 호출, 대기 0회, 보고서 없음, 해당 실행의 forecasts 저장 0건 |
| Gemini·OpenAI HTTP 모의 응답 | 요청 제한 전달, SDK 재시도 비활성화, 429와 일시적 장애의 시도 횟수를 확인했다. Gemini 스키마 관련 400, 503 후 복구, JSON 오류와 캐시 쓰기 실패도 검사했다. |
| C1·C3 재작성 | 정상 수정 시 보고서 생성, 계속 실패 시 한도에서 발행 보류. Streamlit 시간 초과 안내에 공급자 오류 본문이 포함되지 않았다. |
| 프로필 및 브리핑 | 두 프로필의 선정 차이, 무관한 기사 제외, 중복 제거, 캐시 보전, 금융 분기, 프로필 및 피드백 저장을 확인했다. |
| 오프라인 | `python scripts/offline_demo.py --check`에서 6건 모두 통과했다. 별도 테스트에서도 소켓 연결을 금지하고 제공 DB 복사본과 모의 응답으로 전 시나리오를 재생했다. |
| 실제 화면과 공급자 | Chromium에서 브리핑 → NVDA 분석 → HTML 다운로드 버튼을 확인했다. 400px 화면에서 가로 넘침이 없었다. 라이브 수집은 GitHub 4건과 Google Developers 20건 성공, GDELT 실패였다. |
| 전체 회귀 | `python -m pytest -q`에서 **117개 통과**. 기존 63개와 추가 54개다. |

### 백테스트

`python scripts/run_backtest.py`의 평가 가능 사건·종목 조합 440건 중 255건에서 예측했다. 커버리지는 58.0%다. 세 모델 모두 이 중 모멘텀을 비교할 수 있는 동일한 255건을 사용했다.

| 방법 | 적중 | 적중률 |
|---|---:|---:|
| 정량 모델 | 140/255 | 54.9% |
| 항상 상승 | 130/255 | 51.0% |
| 직전 20거래일 모멘텀 | 126/255 | 49.4% |

정량 모델의 명목상 Wilson 95% 구간은 48.8~60.9%다. 한 사건이 여러 종목에 반복되므로 독립 표본으로 단정할 수 없다. LLM 전망이나 투자 성과를 평가한 결과가 아니다.

### 미확인 사항과 제약

실제 API 키가 없어 유료 모델의 응답 품질·할당량·사용 가능 모델을 확인하지 않았다. GDELT 실조회와 Alpha Vantage 이용 조건은 추가 확인이 필요하다. 자동 갱신은 시간 인자를 바꾼 테스트로 간격을 검증했다. 사용자의 장기 선호도, 기사 누락률, TOP 5 정밀도는 측정하지 않았다. 제목·요약 기반 패턴은 문맥을 놓칠 수 있다. C1~C9는 모든 문장의 사실성을 보장하지 않는다.

## 변경 파일

| 역할 | 파일 |
|---|---|
| 실행과 설정 | `app.py`, `config.py`, `.env.example`, `.gitignore`, `requirements.txt`, `requirements-lock.txt` |
| 금융 에이전트 | `src/agents/graph.py`, `src/agents/state.py`, `src/agents/nodes/critic_agent.py`, `history_agent.py`, `news_agent.py`, `report_agent.py` |
| 호출과 근거 | `src/llm/client.py`, `src/data/http.py`, `src/data/news.py`, `src/analysis/backtest.py`, `src/report/render.py` |
| 브리핑 | `src/briefing/__init__.py`, `feeds.py`, `impact.py`, `storage.py`, `src/ui/briefing.py` |
| 시연 | `scripts/build_demo_cache.py`, `scripts/offline_demo.py` |
| 테스트 | `tests/test_llm_retry.py`, `tests/test_evidence.py`, `tests/test_briefing.py`, `tests/test_offline_ui.py` |
| 문서 | `README.md`, `docs/SOURCES.md`, `docs/VERIFICATION.md` |
