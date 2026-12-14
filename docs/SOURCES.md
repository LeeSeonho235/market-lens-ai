# 공개 자료와 사용 범위

## 수집 대상 및 접근 결과

2026년 12월 14일 UTC에 개발 환경에서 확인했다. 서비스 응답과 이용 조건은 바뀔 수 있다. 아래 소프트웨어 라이선스와 각 사이트 콘텐츠의 권리는 별개다.

| 대상 | 확인한 동작과 제약 | 적용 |
|---|---|---|
| [GitHub Releases](https://docs.github.com/en/rest/releases/releases#get-the-latest-release) | 공개 릴리스 조회 성공. [인증 없는 공개 REST 요청](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)은 보통 IP당 시간당 60회다. | [LangGraph](https://github.com/langchain-ai/langgraph/releases), [Streamlit](https://github.com/streamlit/streamlit/releases), [Google Gen AI](https://github.com/googleapis/python-genai/releases), [OpenAI Python](https://github.com/openai/openai-python/releases) 각 1건. 자동 갱신 기준 시간당 24회다. 태그와 링크, 변경 목록 중 최대 2줄·380자만 선별한다. |
| [Google Developers RSS](https://developers.googleblog.com/feeds/posts/default/) | 20건을 수집했다. [사이트 약관](https://developers.google.com/terms/site-terms)과 개별 게시물의 별도 표시를 확인해야 한다. | 공식 도메인의 제목·발표일·링크만 사용한다. |
| [GDELT DOC 2.0](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/) | 문서 접근 성공. 공개 시험 질의는 HTTP 503, 앱 질의는 FetchError였다. | 최근 하루 영어 기사 최대 75건. 포착 시각과 발행일을 구별한다. 기사 본문을 저장하지 않는다. 공급자 장애 시 지난 성공 캐시를 유지한다. |
| [Alpha Vantage](https://www.alphavantage.co/documentation/) | 이 환경에서는 문서와 [약관](https://www.alphavantage.co/terms_of_service/) 조회에 HTTP 403이 반환됐다. 키 기반 실조회는 하지 않았다. | 기존 금융 뉴스 수동 경로만 유지했다. 추가 자동 수집에서 제외했다. 사용 요금제의 한도와 재배포 조건을 확인해야 한다. |
| [Gemini 공식 변경 기록](https://ai.google.dev/gemini-api/docs/changelog), [공식 SDK Atom](https://github.com/googleapis/python-genai/releases.atom), [Python 블로그](https://blog.python.org/feeds/posts/default?alt=rss) | 공개 URL에서 HTTP 200을 확인했다. | 조사 후보로만 검토했다. 앱의 운영 피드 목록에 추가하지 않았다. |

프로필은 공개 검색어에 포함되지 않는다. **AI 한국어 요약과 영향 분석**은 선택된 뉴스의 제목·제공 요약·분류와 기술 또는 프로젝트 일치 여부 두 값만 보낸다. 프로젝트명, 코드, 파일 경로, 프로필 전문은 보내지 않는다. **시장 분석 실행**은 기존 금융 그래프로 기사 메타데이터와 선택한 종목을 넘긴다. 기존 그래프의 프롬프트·응답과 실행 기록은 금융 DB에 남는다. 실사용 DB와 `.env`는 공유에서 제외한다.

기존 금융 계열은 [SEC EDGAR](https://www.sec.gov/edgar/sec-api-documentation), Alpha Vantage, [FRED](https://fred.stlouisfed.org/), [yfinance](https://github.com/ranaroussi/yfinance), [Tiingo](https://www.tiingo.com/), [Stooq](https://stooq.com/)와 `data/events/export_controls.csv`의 개별 출처를 사용한다. 이번 검증은 제공 데이터 기준이며 원공시 재수집 및 외부 재배포 권리 검토를 대신하지 않는다.

## 코드 참고 자료

| 구현 | 확인한 라이선스 | 적용 판단 |
|---|---|---|
| [LangGraph StateGraph](https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/langgraph/graph/state.py) | MIT | 기존 조건부 경로를 활용해 검증 보류 시 중단한다. |
| [Streamlit fragment](https://github.com/streamlit/streamlit/blob/develop/lib/streamlit/runtime/fragment.py) | Apache-2.0 | 앱 연결 중 주기 갱신에 사용한다. |
| [Google Gen AI](https://github.com/googleapis/python-genai/blob/main/google/genai/types.py), [OpenAI Python](https://github.com/openai/openai-python#retries) | Apache-2.0 | SDK의 재시도 수와 제한 시간 단위를 검토했다. |
| [Pydantic](https://github.com/pydantic/pydantic/blob/main/pydantic/main.py) | MIT | 개인 영향 요약을 별도 JSON 스키마로 제한한다. 사용자가 입력한 뉴스와 시스템 지시를 구분한다. |
| [packaging](https://github.com/pypa/packaging/blob/main/src/packaging/requirements.py) | Apache-2.0 또는 BSD-2-Clause | 선언·버전 비교에 사용한다. 기존 간접 의존성을 직접 명시했다. |
| [feedparser](https://github.com/kurtmckee/feedparser/blob/main/LICENSE) | BSD-2-Clause | RSS와 Atom 처리 후보였다. 현재는 단일 공식 피드에 표준 XML 파서를 사용한다. |
| [scikit-learn cosine similarity](https://github.com/scikit-learn/scikit-learn/blob/main/sklearn/metrics/pairwise.py) | BSD-3-Clause | 제목 유사도 방식을 검토하고 프로젝트의 기존 문자 3그램 구현을 재사용했다. |
| [spaCy EntityRuler](https://github.com/explosion/spaCy/blob/master/spacy/pipeline/entityruler.py) | MIT | 패턴 기반 분류를 참고했다. 추가 모델 없이 기존 종목 별칭과 규칙을 사용한다. |

검토한 외부 프로젝트의 코드를 복사하거나 모델 파일을 번들에 넣지 않았다. 새 라이브러리 전체의 법률 검토 또는 외부 서비스 운영 승인을 의미하지 않는다.

## v2 조사 · 2026-12-15 KST

최근 활동은 공개 GitHub REST의 pushed_at UTC 날짜다. 모두 archived=false였다. 날짜는 지원을 보장하지 않는다. 라이선스는 저장소 단위이며 제품 화면이나 금융 데이터의 재배포 권한을 뜻하지 않는다.

|저장소 및 문서|라이선스 · 최근 푸시|비용, 호환성과 결정|
|---|---|---|
|[OpenBB](https://github.com/OpenBB-finance/OpenBB) · [develop LICENSE](https://github.com/OpenBB-finance/OpenBB/blob/develop/LICENSE)|Apache-2.0 · 2026-11-29|금융 공급자와 분석 분리만 참고. 별도 플랫폼 도입과 재수집은 DB 중복 비용이 커 제외.|
|[Plotly](https://github.com/plotly/plotly.py)|MIT · 2026-12-11|설치된 차트 유지. CAR과 표본 그래프의 반응형 레이아웃에 활용.|
|[Recommenders](https://github.com/recommenders-team/recommenders)|MIT · 2026-12-14|개인화 후보와 순위 분리 참고. 단일 사용자라 학습 자료가 없고 학습 의존성이 커 모델은 미채택.|
|[scikit-learn](https://github.com/scikit-learn/scikit-learn)|BSD-3-Clause · 2026-12-14|코사인 기반 중복 제거. 작은 피드는 기존 문자 벡터로 충분해 패키지 추가 없음.|
|[packaging](https://github.com/pypa/packaging/blob/main/LICENSE) · [SpecifierSet](https://packaging.pypa.io/en/stable/specifiers.html)|Apache-2.0 또는 BSD-2-Clause · 2026-12-13|기존 의존성으로 명시적 범위만 평가. 범용 자연어 모델 도입 비용 없음.|
|[CPython](https://github.com/python/cpython/blob/main/LICENSE) · [ast](https://docs.python.org/3/library/ast.html) · [symtable](https://docs.python.org/3/library/symtable.html)|PSF License 및 이전 버전 조항 · 2026-12-14|표준 라이브러리의 이름 결합과 중첩 범위 규칙 참고. 정적 방문자로 호출 근거만 채택.|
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
