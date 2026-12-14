# 기준 소스 조사 · d9180cd

## 데이터베이스

- meta · 5행 · key, value
- prices · 24032행 · ticker, date, adj_close, close, volume
- events · 265행 · event_id, event_type, scope, ticker, announced_date, announced_time_et, session, time_known, t0, attrs_json, title, description, source_name, source_url, verified
- event_returns · 445행 · event_id, ticker, t0, car1, car5, car20, raw1, raw5, raw20, mkt1, mkt5, mkt20, pre5, overlap1, overlap5, overlap20, path_json
- news · 0행 · news_id, published_at_utc, source, title, url, summary, tickers, provider, dedup_group
- llm_cache · 0행 · key, provider, model, task, prompt, response, created_at
- runs · 0행 · run_id, created_at, mode, scenario, state_json
- forecasts · 0행 · run_id, created_at, ticker, event_type, query_t0, lean, confidence, horizon_days, base_date, base_close, base_spy, payload_json

## 추적 파일별 조사

|경로|내용 또는 함수·검사|
|---|---|
| `.env.example` | 로컬 설정의 예시 |
| `.gitignore` | # 비밀 키 .env  # 파이썬 __pycache__/ *.pyc .venv/ venv/ .pytest_c |
| `.streamlit/config.toml` | [theme] base = "dark" primaryColor = "#2dd4bf" backgroundCol |
| `README.md` | MARKET LENS AI · 이 복사본 실행하기 · macOS 및 Linux · Windows PowerShell에서는 위 줄 대신 .\.venv\Scripts\Activate.ps1 · 핵심 아이디어 · 5개 에이전트 (LangGraph) · 라이브 설정과 회귀 검사 · 키 없이 화면부터 보고 싶을 때 (개발용) · 데이터 출처와 주의점 · 계산 정의 · 시연 시나리오 (`data/scenarios.json`) · 폴더 구조 · 문제 해결 · 재작성과 장애 처리 |
| `TODO.md` | TODO — 시연(12/17 목 10:00)까지 · 12/14(월) 밤 — M0: 실제 데이터로 DB 구축 · 12/15(화) — M1: 실제 LLM으로 끝까지 · 12/16(수) — M2: 데모 고정 · 12/17(목) 아침 · 시간이 남으면 (P1/P2) · 발표 예상 질문 |
| `app.py` | MARKET LENS AI — Streamlit 대시보드. load_store · md |
| `config.py` | MARKET LENS AI 전역 설정. _env_bool · _timeout_seconds |
| `data/events/export_controls.csv` | announced_date,session,direction,scope,named_tickers,affected_tickers,title,source_url,source_type,verified,note |
| `data/market_lens.db` | 금융 원본 · 위 스키마 참조 |
| `data/processed/.gitkeep` | 빈 폴더 유지 |
| `data/processed/prices.csv` | ticker,date,adj_close,close,volume,source |
| `data/raw/.gitkeep` | 빈 폴더 유지 |
| `data/scenarios.json` | 금융 시나리오 6건 |
| `docs/SOURCES.md` | 공개 자료와 사용 범위 · 수집 대상 및 접근 결과 · 코드 참고 자료 |
| `docs/VERIFICATION.md` | MARKET LENS AI 변경·검증 기록 · 기준과 범위 · 데이터 흐름 · 실행 결과 · 백테스트 · 미확인 사항과 제약 · 변경 파일 |
| `requirements-lock.txt` | 15개 패키지 제약 |
| `requirements.txt` | 15개 패키지 제약 |
| `scripts/build_all.py` | 데이터 전체 구축: 가격 → 사건(실적·FOMC·수출 규제) → 사건 수익률 → DB. step_prices · main |
| `scripts/build_demo_cache.py` | 데모 캐시 생성 + 오프라인 재생 확인(피드백 반영). run_one · summarize · verified · main |
| `scripts/doctor.py` | 환경 점검: .env 키, DB, 사건 수, 수출 규제 확인 상태, 데모 캐시 크기. line · main |
| `scripts/offline_demo.py` | 원본 DB를 수정하지 않고 6개 시나리오를 모의 실행한 뒤 캐시 전용 앱을 연다. main |
| `scripts/run_backtest.py` | 정량 코어 백테스트 실행 → data/backtest_results.csv (+ 예측 상세 CSV). main |
| `scripts/update_prices.py` | 가격 증분 업데이트 후 사건 수익률 재계산(시연 당일 아침용). main |
| `src/__init__.py` | 패키지 초기화 |
| `src/agents/__init__.py` | 패키지 초기화 |
| `src/agents/checks.py` | 검증 에이전트의 결정론적 체크 C1~C9 (PLAN §9.2 + 피드백 반영). find_raw_numbers · sanitize_numbers · _norm_ref · forecast_texts · all_refs · check_forecast · check_sample |
| `src/agents/common.py` | 노드들이 같이 쓰는 도우미. load_prompt · dumps · attrs_ko · numberless_label · badge_value |
| `src/agents/facts.py` | Fact 레지스트리: 코드가 계산한 숫자에 F1, F2... ID를 붙인다. fmt_pct · fmt_num · FactRegistry |
| `src/agents/graph.py` | LangGraph 상태 그래프: 5개 에이전트 + 검증 후 재분석 루프. _route_after_news · _safe · _route_after_critic · _guard · next_stage · build_graph · initial_state · stream · run · save_run · mermaid |
| `src/agents/nodes/__init__.py` | 패키지 초기화 |
| `src/agents/nodes/critic_agent.py` | 4) 검증 에이전트 — 악마의 변호인. _mock · _counter_case · run · route |
| `src/agents/nodes/forecast_agent.py` | 3) 전망 분석 에이전트 (LLM). 숫자는 Fact ID로만 인용한다. build_prompt · _mock · run |
| `src/agents/nodes/history_agent.py` | 2) 과거 사건 분석 에이전트 (코드 중심). _f · _similar_records · run |
| `src/agents/nodes/news_agent.py` | 1) 뉴스 수집·분석 에이전트 (LLM): 사건 유형·종목·속성 분류 + 한국어 요약. _news_block · _mock · _query_date · _match_db_event · run |
| `src/agents/nodes/report_agent.py` | 5) 보고서 생성 에이전트. 구조화된 보고서 데이터를 만들고 전망을 저장한다. _mock · _fallback · _save_forecast · run |
| `src/agents/prompts/critic.md` | 너는 MARKET LENS AI의 "검증 에이전트(악마의 변호인)"다. 전망 분석 에이전트가 쓴 전망에 반대 입장에서 가장 강 |
| `src/agents/prompts/forecast.md` | 너는 MARKET LENS AI의 "전망 분석 에이전트"다. 코드가 계산한 과거 유사 사건 통계(Fact 표)를 근거로 조건부 |
| `src/agents/prompts/news.md` | 너는 MARKET LENS AI의 "뉴스 수집·분석 에이전트"다. 영어·한국어 금융 뉴스를 읽고 사건을 분류한다.  규칙 1. |
| `src/agents/prompts/report.md` | 너는 MARKET LENS AI의 "보고서 생성 에이전트"다. 이미 검증을 거친 전망을 투자자가 읽기 쉬운 요약으로 정리한다. |
| `src/agents/schemas.py` | LLM 출력 스키마(pydantic). 모든 LLM 응답은 여기 정의된 모양으로 검증한다. NewsAttrs · NewsAnalysis · RefItem · Scenario · Forecast · CounterCase · ReportSummary |
| `src/agents/state.py` | LangGraph 상태 정의. LensState · trace_event |
| `src/analysis/__init__.py` | 패키지 초기화 |
| `src/analysis/backtest.py` | 정량 코어 백테스트 (PLAN §11). wilson · _momentum · run · summarize |
| `src/analysis/context.py` | 시장 환경 지표(코드 계산 → Fact). 악마의 변호인이 '과거와 지금의 차이'를 말할 때 쓴다. _asof · price_features · macro_features · then_vs_now |
| `src/analysis/datastore.py` | 분석에 필요한 데이터를 한 번 읽어 메모리에 둔다(에이전트·화면·백테스트 공용). Store · _load_context · get_store · reset_store · save_context |
| `src/analysis/event_study.py` | 이벤트 스터디 계산 (PLAN §7). 모든 수치는 여기서 코드로 계산한다. daily_returns · window_stats · compute_event_returns · mark_overlaps · bootstrap_ci · aggregate · confidence_label · base_lean |
| `src/analysis/similarity.py` | 유사 사건 검색 (PLAN §8 + 피드백 반영). Query · _named · attr_score · candidates · mask_unknown_at_query · search_with_expansion · future_leak · opposite_sign |
| `src/analysis/textsim.py` | 가벼운 텍스트 유사도: 문자 3-gram 빈도 벡터 + 코사인. text_vector · cosine · similarity |
| `src/briefing/__init__.py` | 기술 뉴스 모니터링과 로컬 개인화. |
| `src/briefing/feeds.py` | 공개 질의만 사용한다. 기사 본문이나 사용자 프로필을 공급자에게 요청하지 않는다. safe_url · utc · date_text · release · parse_feed · blog · gdelt · sources · refresh · articles |
| `src/briefing/impact.py` | 로컬 후보 선정과 시장 분석 분기. 외부 모델은 명시적으로 선택한 카드만 보조한다. matches · by_topic · market · assess · rank · samples · Insight · analyze |
| `src/briefing/project.py` | 신뢰하지 않는 프로젝트도 임포트·설치·압축 해제 없이 정적으로만 읽는다. sources · Dependency · Inventory · scan |
| `src/briefing/storage.py` | 단일 사용자용 로컬 저장소. 금융 DB·수집 원본과 분리한다. Profile · local_db · load_profile · save_profile · mark · feedback · reserve · finish · feeds |
| `src/data/__init__.py` | 패키지 초기화 |
| `src/data/alphavantage.py` | Alpha Vantage: 실적 EPS(예상/발표/서프라이즈)와 최근 뉴스. _call · earnings · filings_from_earnings · news_sentiment |
| `src/data/calendar.py` | 거래일 캘린더와 사건 기준일(T0) 정렬. TradingCalendar · session_from_time · parse_time_et · to_et · align_t0 · align_t0_from_datetime · nan_if_none |
| `src/data/edgar.py` | SEC EDGAR에서 실적 발표(8-K Item 2.02) 시각을 가져온다. _headers · _fetch · _frame · earnings_filings |
| `src/data/events_builder.py` | 3개 사건 유형을 하나의 events 테이블로 모은다. surprise_class · _row · build_earnings · build_fomc · load_export_csv · build_export · to_frame |
| `src/data/fred.py` | FRED: 기준금리 변경(FOMC) 사건과 시장 환경 지표. series · fomc_events · context_frame |
| `src/data/http.py` | 외부 API 호출 공통부: 원본 응답을 data/raw/에 저장해 같은 요청을 다시 보내지 않는다. FetchError · raw_path · get · cached_json · cached_text · short_hash |
| `src/data/news.py` | 최근 뉴스 수집(GDELT DOC 2.0, Alpha Vantage)과 중복 제거. fetch_gdelt · _norm_title · dedup · tag_tickers · save_news · refresh_recent_news · load_recent_news |
| `src/data/prices.py` | 가격 데이터: yfinance로 한 번 받아 CSV로 고정하고, 이후에는 파일만 읽는다. _from_yfinance · _from_tiingo · _from_stooq · download_prices · save_prices · load_prices_long · to_wide · update_prices_incremental · split_continuity_issues |
| `src/data/synthetic.py` | 개발·테스트용 합성 데이터. **실제 시장 데이터가 아니다.** make_prices · make_earnings · make_fomc · make_context |
| `src/db.py` | SQLite 접근 도우미. 테이블 정의는 여기 한 곳에만 둔다. set_db_path · db_path · connect · init_db · db_exists · read_df · replace_table · execute · query_one · set_meta · get_meta |
| `src/llm/__init__.py` | 패키지 초기화 |
| `src/llm/client.py` | LLM 호출 단일 창구: 공급자(gemini/openai/mock) 추상화 + SQLite 캐시 + 재시도. CacheMiss · LLMError · LLMResult · provider_and_model · cache_key · _cache_get · _cache_put · _extract_json · _status · _call_gemini · _call_openai · complete_json · schema_hint |
| `src/report/__init__.py` | 패키지 초기화 |
| `src/report/charts.py` | plotly 차트. _layout · car_path · mean_bars · backtest_bars |
| `src/report/render.py` | 다운로드용 HTML 보고서(밝은 테마, 인쇄 가능, 11개 섹션 고정 순서). limitations · actual_html · render |
| `src/scenarios.py` | 시연 시나리오(data/scenarios.json)를 그래프 입력으로 바꾼다. load · by_id · _auto_news · to_inputs |
| `src/ui/__init__.py` | 패키지 초기화 |
| `src/ui/briefing.py` | Streamlit 브리핑 화면. 고정 공개 피드와 로컬 프로필의 경계를 유지한다. split · profile_editor · app_inventory · inventory_editor · stamp · fetch_items · evidence_details · market_button · insight_button · show_card · show |
| `src/ui/components.py` | 화면·HTML 보고서 공용 조각(HTML 문자열을 돌려준다). esc · _isnan · signcls · heat_style · badge · render_refs · ticker_header · kpi_cards · base_rate_table · similar_table · factor_list · _extra_refs · scenario_cards · timeline · sources_panel · facts_table · issues_box · query_line · level_note · news_feed |
| `src/ui/style.py` | 화면 스타일. 벤치마킹(Perplexity 다크 레이아웃, Yahoo 히트맵 표, Finviz 배지, TradingView 타임라인)을 반영. css |
| `tests/conftest.py` | 테스트 공용: 임시 폴더에 합성 데이터 DB를 만들고 mock LLM으로 설정한다(네트워크 불필요). synthetic_store |
| `tests/test_briefing.py` | 실제 계정·사용자 파일과 분리한 브리핑 회귀 검사. local · archive · test_profile_and_feedback · test_interest_is_not_confirmation · test_no_forced_ticker · test_real_announcement_rules · test_dedup_and_cache_on_failure · test_gdelt_seen_not_published · test_rss_and_atom_only_store_metadata · test_official_release · test_local_only_static_analysis · test_minimum_llm_payload · test_briefing_to_finance_and_guard · test_context_without_announcement_does_not_enable_analysis · test_cache_handles_empty_response |
| `tests/test_checks.py` | test_c1_no_false_positive · test_c1_catches_raw_numbers · base_fc · codes · test_clean_forecast_passes · test_c1_c3_injected_sentence · test_c2_unknown_id · test_c4_overconfident · test_c5_contradiction_without_reason · test_c6_overlap_not_mentioned · test_c7_counterexample_not_mentioned · test_c8_c9 |
| `tests/test_event_study.py` | make_wide · test_car_jump_only_on_t0 · test_incomplete_window_is_nan · test_aggregate_and_labels · test_split_continuity_detects_unadjusted |
| `tests/test_evidence.py` | test_future_announcement_is_not_a_match · test_equal_comparison_population |
| `tests/test_graph.py` | mock LLM + 합성 데이터로 5노드 그래프를 끝까지 돌린다. run_sc · nodes · test_main_scenario_passes · test_injected_error_triggers_rewrite · test_msft_shows_search_expansion · test_demo_mode_replays_from_cache · test_demo_mode_cache_miss_is_reported · test_out_of_scope_stops · test_report_html_renders · test_backtest_runs |
| `tests/test_llm_retry.py` | Exercise the Gemini and OpenAI SDKs with intercepted HTTP. No real API credentials. send · reply · generate · test_fail_fast · test_transient · test_final_failure_no_sleep · test_bad_schema · test_read_timeout · test_local_write_error · test_injected_rewrite_graph · test_sdk_budget_and_timeout · test_json_budget_is_shared · test_schema_fallback_cannot_start_third_call · test_unresolved_never_published · test_timeout_env |
| `tests/test_offline_ui.py` | 임시 DB에서 네트워크를 차단한 채 실제 Streamlit 위젯과 시나리오를 검증한다. offline · test_six_offline · test_profile_buttons_and_market_button · test_ui_timeout_does_not_expose_detail |
| `tests/test_parsers.py` | 외부 API 응답 파싱 테스트(가짜 응답으로, 네트워크 없이). Resp · raw_tmp · test_fred_fomc_effective_date_shifted · test_edgar_item_202_parsed_as_eastern · test_alphavantage_earnings_and_join · test_alphavantage_rate_limit_not_cached · test_gdelt_parse_and_dedup · test_yfinance_frame_conversion · test_export_csv_verified_filter |
| `tests/test_similarity.py` | q_for · test_tighten_query_never_mixes_ease_before_l3 · test_no_future_events · test_msft_expands_to_l2 · test_mask_returns_not_known_at_query_time |
| `tests/test_t0.py` | cal · test_post_close_goes_next_day · test_premarket_same_day · test_intraday_same_day_flag · test_post_close_before_holiday_skips_holiday · test_unknown_time_on_weekend_goes_next_trading_day · test_utc_input_converted_to_et · test_session_boundaries |

## 데이터 경계와 결함 재현

- 번들 헤드 d9180cd8730edc290f6744b7f24f46095a6f5379를 복제하여 소스 ZIP의 85개 파일과 대조했다. SQLite 읽기 전용 스키마와 행 수는 위와 같다. news, llm_cache, runs, forecasts가 비어 있어 기본 Streamlit 진입만으로 캐시 데모를 실행할 수 없다. offline_demo가 임시 복사본을 채운다. TODO의 실계정 리허설과 데이터 재구축은 완료 기록으로 간주하지 않았다.
- 공개 공급자별 reserve / finish → URL 및 제목 정규화 → 로컬 단일 프로필과 프로젝트 대조 → 순위 → 선택 전송. 프로필, 읽음 상태와 피드는 별도 SQLite에 남는다. 기존 UI는 매번 ZIP을 파싱하고 기사 중복의 다른 출처를 버린다. 입력과 표시가 app.py에 집중돼 있다.
- 초기 pytest 117건, 모의 캐시 전용 6건 통과. 440건 중 255건 예측, 54.9%, 항상 상승 51.0%, 모멘텀 49.4%로 재계산했다.
- 빈 프로필로 가상 Pandas <4.0 read_csv 지원 종료를 넣었을 때 버전 3.1.2, app.py 336행이 확인되지만 rank 결과는 비었다. assess의 선정 이유에 evidence가 빠져 있었다. LangGraph versions before 1.0은 비교식 정규식에 없어 None이었다. import pandas as pd 뒤 def shadow(pd) 안의 pd.read_csv()도 파일 전체 별칭 표 때문에 잘못 검출됐다.
- 뉴스 노드는 기사와 종목에서 사건과 T0를 추출한다. 과거 노드는 T0 이전 표본을 검색하고 관측 완료된 반응, 집계, 사실 ID를 만든다. 전망 노드는 근거 ID를 인용한다. 검증 노드는 C1~C9 및 반론을 검사해 재작성, 재검색, 보류, 발행을 고른다. 보고서 노드는 통과 결과만 저장한다. 오류는 안전한 상태로 반환한다. 이전 trace는 경과시간과 실패 시 API 시도량이 빠져 있었고 실행 이력, 보고서 표시는 중복돼 있었다.
- 기존 설명의 자동 수집은 열린 세션에서만 동작한다. 기본 README의 가격과 캐시 갱신 지침은 원본을 바꿀 수 있다. 과거 성능 CSV는 버전 관리에서 제외돼 배포 직후 비어 있다. 검증은 실제 사용 계정의 응답 품질을 포함하지 않는다.
