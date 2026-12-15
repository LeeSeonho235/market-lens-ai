# 공개 자료와 사용 범위

## v2.4 운영 경로와 계산 근거

웹에서 쓰는 공개 피드와 Actions에서 쓰는 출처는 각각 [수집 범위](FEEDS.md)와 [알림 안내](NEWS_ALERTS.md)를 참고한다. 출처별 성공 이력은 실제 수집 당시의 상태를 보여 준다. 분류할 수 있는 섹터 목록만으로 해당 뉴스가 모두 공급된다고 볼 수 없다.

- [연준 2025-09-17 성명](https://www.federalreserve.gov/newsevents/pressreleases/monetary20250917a.htm)과 [2025-10-29 성명](https://www.federalreserve.gov/newsevents/pressreleases/monetary20251029a.htm)의 결정 문구에서 각각 25bp 인하를 확인했다. 제목만으로 방향을 추정하지 않는다. 원문 파서가 허용된 공식 성명에서 방향과 폭을 확인하지 못하면 수치 비교를 보류한다.
- [NYSE 거래 시간과 휴장일](https://www.nyse.com/trade/hours-calendars)을 참고해 동부 시간 기준 통상 폐장과 정기 조기 폐장을 구분한다. 주가 반응에는 제공 DB의 수정종가를 사용한다. [검산 근거](VERIFICATION.md)에서 날짜와 표본을 확인할 수 있다.
- 웹과 알림이 공유하는 규칙 분석은 로컬에서 처리한다. 프로필을 공개 피드에 검색어로 보내지 않는다. 별도로 AI 종목 분석을 실행할 때는 선택한 기사와 종목이 금융 그래프에 들어가고, 모델 공급자와의 통신에 비용이 발생할 수 있다. 금융 DB에는 프롬프트·응답과 실행 이력이 남을 수 있어 실제 사용 DB와 `.env`를 공유에서 제외한다.

## 이전 버전의 수집 대상과 접근 결과

2026년 12월 14일 UTC에 개발 환경에서 확인한 이전 경로다. 당시 목록에는 현재 사용하지 않는 공급자도 포함된다. 서비스 응답과 이용 조건은 바뀔 수 있다. 아래 소프트웨어 라이선스와 각 사이트 콘텐츠의 권리는 별개다.

| 대상 | 확인한 동작과 제약 | 적용 |
|---|---|---|
| [GitHub Releases](https://docs.github.com/en/rest/releases/releases#get-the-latest-release) | 공개 릴리스 조회 성공. [인증 없는 공개 REST 요청](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)은 보통 IP당 시간당 60회다. | [LangGraph](https://github.com/langchain-ai/langgraph/releases), [Streamlit](https://github.com/streamlit/streamlit/releases), [Google Gen AI](https://github.com/googleapis/python-genai/releases), [OpenAI Python](https://github.com/openai/openai-python/releases) 각 1건. 자동 갱신 기준 시간당 24회다. 태그와 링크, 변경 목록 중 최대 2줄·380자만 선별한다. |
| [Google Developers RSS](https://developers.googleblog.com/feeds/posts/default/) | 20건을 수집했다. [사이트 약관](https://developers.google.com/terms/site-terms)과 개별 게시물의 별도 표시를 확인해야 한다. | 공식 도메인의 제목·발표일·링크만 사용한다. |
| [GDELT DOC 2.0](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/) | 문서 접근 성공. 공개 시험 질의는 HTTP 503, 앱 질의는 FetchError였다. | 최근 하루 영어 기사 최대 75건. 포착 시각과 발행일을 구별한다. 기사 본문을 저장하지 않는다. 공급자 장애 시 지난 성공 캐시를 유지한다. |
| [Alpha Vantage](https://www.alphavantage.co/documentation/) | 이 환경에서는 문서와 [약관](https://www.alphavantage.co/terms_of_service/) 조회에 HTTP 403이 반환됐다. 키 기반 실조회는 하지 않았다. | 기존 금융 뉴스 수동 경로만 유지했다. 추가 자동 수집에서 제외했다. 사용 요금제의 한도와 재배포 조건을 확인해야 한다. |
| [Gemini 공식 변경 기록](https://ai.google.dev/gemini-api/docs/changelog), [공식 SDK Atom](https://github.com/googleapis/python-genai/releases.atom), [Python 블로그](https://blog.python.org/feeds/posts/default?alt=rss) | 공개 URL에서 HTTP 200을 확인했다. | 조사 후보로만 검토했다. 앱의 운영 피드 목록에 추가하지 않았다. |

기존 금융 계열은 [SEC EDGAR](https://www.sec.gov/edgar/sec-api-documentation), Alpha Vantage, [FRED](https://fred.stlouisfed.org/), [yfinance](https://github.com/ranaroussi/yfinance), [Tiingo](https://www.tiingo.com/), [Stooq](https://stooq.com/)와 `data/events/export_controls.csv`의 개별 출처를 사용한다. 이번 검증은 제공 데이터 기준이며 원공시 재수집 및 외부 재배포 권리 검토를 대신하지 않는다.

## 코드 참고 자료

| 구현 | 확인한 라이선스 | 적용 판단 |
|---|---|---|
| [LangGraph StateGraph](https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/langgraph/graph/state.py) | MIT | 기존 조건부 경로를 활용해 검증 보류 시 중단한다. |
| [Streamlit fragment](https://github.com/streamlit/streamlit/blob/develop/lib/streamlit/runtime/fragment.py) | Apache-2.0 | 앱 연결 중 주기 갱신에 사용한다. |
| [Google Gen AI](https://github.com/googleapis/python-genai/blob/main/google/genai/types.py), [OpenAI Python](https://github.com/openai/openai-python#retries) | Apache-2.0 | SDK의 재시도 수와 제한 시간 단위를 검토했다. |
| [Pydantic](https://github.com/pydantic/pydantic/blob/main/pydantic/main.py) | MIT | 프로필, 설정과 모델 결과를 정해진 형식으로 검증한다. |
| [feedparser](https://github.com/kurtmckee/feedparser/blob/main/LICENSE) | BSD-2-Clause | RSS와 Atom 처리 후보였다. 현재는 공개 피드에 표준 XML 파서를 사용한다. |
| [scikit-learn cosine similarity](https://github.com/scikit-learn/scikit-learn/blob/main/sklearn/metrics/pairwise.py) | BSD-3-Clause | 제목 유사도 방식을 검토하고 기존 문자 3그램 구현을 재사용했다. |
| [spaCy EntityRuler](https://github.com/explosion/spaCy/blob/master/spacy/pipeline/entityruler.py) | MIT | 패턴 기반 분류를 참고했다. 추가 모델 없이 기존 종목 별칭과 규칙을 사용한다. |

검토한 외부 저장소의 코드를 복사하거나 모델 파일을 번들에 넣지 않았다. 새 라이브러리 전체의 법률 검토 또는 외부 서비스 운영 승인을 의미하지 않는다.

## v2 조사 · 2026-12-15 KST

최근 활동은 공개 GitHub REST의 pushed_at UTC 날짜다. 모두 archived=false였다. 날짜는 지원을 보장하지 않는다. 라이선스는 저장소 단위이며 제품 화면이나 금융 데이터의 재배포 권한을 뜻하지 않는다.

|저장소 및 문서|라이선스 · 최근 푸시|비용, 호환성과 결정|
|---|---|---|
|[OpenBB](https://github.com/OpenBB-finance/OpenBB) · [develop LICENSE](https://github.com/OpenBB-finance/OpenBB/blob/develop/LICENSE)|Apache-2.0 · 2026-11-29|금융 공급자와 분석 분리만 참고. 별도 플랫폼 도입과 재수집은 DB 중복 비용이 커 제외.|
|[Plotly](https://github.com/plotly/plotly.py)|MIT · 2026-12-11|설치된 차트 유지. CAR과 표본 그래프의 반응형 레이아웃에 활용.|
|[Recommenders](https://github.com/recommenders-team/recommenders)|MIT · 2026-12-14|개인화 후보와 순위 분리 참고. 단일 사용자라 학습 자료가 없고 학습 의존성이 커 모델은 미채택.|
|[scikit-learn](https://github.com/scikit-learn/scikit-learn)|BSD-3-Clause · 2026-12-14|코사인 기반 중복 제거. 작은 피드는 기존 문자 벡터로 충분해 패키지 추가 없음.|
|[Streamlit](https://github.com/streamlit/streamlit) · [탭](https://docs.streamlit.io/develop/api-reference/layout/st.tabs)|Apache-2.0 · 2026-12-14|검증한 1.68 탭과 fragment 활용. React 전환 비용 없음.|
|[LangGraph](https://github.com/langchain-ai/langgraph) · [streaming](https://docs.langchain.com/oss/python/langgraph/streaming)|MIT · 2026-12-14|기존 updates와 조건 분기를 재사용. 외부 추적 서버 없음.|
|[Gemini SDK](https://github.com/googleapis/python-genai) · [프롬프트](https://ai.google.dev/gemini-api/docs/prompting-strategies)|Apache-2.0 · 2026-12-14|기존 지시와 데이터 분리, JSON 유지. 실제 호출은 공급자 요금 적용.|
|[OpenAI SDK](https://github.com/openai/openai-python) · [구조화 출력](https://platform.openai.com/docs/guides/structured-outputs)|Apache-2.0 · 2026-12-14|기존 JSON 모드와 로컬 검증 유지. 모든 모델의 strict 지원을 가정하지 않음.|
|[Pydantic](https://github.com/pydantic/pydantic)|MIT · 2026-12-14|설치된 v2 스키마 검증과 별도 금융 규칙을 함께 사용.|
|[Radix Colors](https://github.com/radix-ui/colors)|MIT · 2025-12-17|명암과 의미별 단계 참고. CSS 변수로 구현해 JS 의존성 없음.|

### 제품 화면 설계

상용 제품은 공개 정보 구조만 검토했다. 별도 비용이나 제품 의존성은 없고 화면·자산·로고를 가져오지 않았다. 아래 공개 페이지 확인일은 위와 같다. 변경일과 내부 화면을 확인하지 못한 곳은 비교 가설로만 사용했다.

- [TradingView](https://www.tradingview.com/markets/stocks-usa/)의 요약, 섹터, 실적, 가격 목록에서 요약 → 상세 순서와 고정폭 숫자 정렬을 채택했다. [Linear](https://linear.app/features)는 짧은 단계명과 상태 중심 이동을 참고했다.
- [Vercel Geist](https://vercel.com/geist/introduction)와 [Observability](https://vercel.com/docs/observability)는 글자 위계, 반복 간격, 오류에서 개별 실행으로 내려가는 동선을 참고했다. 문서의 React 구현은 사용하지 않았다.
- [Perplexity Finance](https://www.perplexity.ai/finance)는 제목만, [토스증권](https://www.tossinvest.com/)은 브라우저 안내까지만 제공됐다. 핵심 설명 옆에 출처 배치, 한국식 색상 선택과 쉬운 단위 설명을 자체 구현했다.
- [Bloomberg Terminal](https://www.bloomberg.com/professional/products/bloomberg-terminal/)과 [Finviz](https://finviz.com/)는 HTTP 403으로 상세 검토가 제한됐다. 정보 밀도와 비교표를 검토 기준으로 두고 좁은 화면에는 별도 표 스크롤과 세로 배치를 적용한다.
