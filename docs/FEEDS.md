# v2.4 뉴스 출처와 관측 범위

웹과 GitHub Actions는 11개 RSS의 수집기와 원문 검증 규칙을 공유한다. 웹 프로필·피드 캐시와 단체방의 설정·발송 기록은 독립적이다. 분류기가 14개 섹터를 지원해도 피드에 해당 주제의 새 기사가 없으면 트렌드나 알림에 표시되지 않는다.

## 신규 공개 피드 실측

2026년 12월 16일 오전 KST에 로컬의 Actions 최소 패키지 환경에서 공개 피드를 조회했다. 건수는 한 번에 읽은 항목과 유효성 검사를 통과한 항목이다. 주제별 건수는 제목 키워드 또는 출처별 분류 결과이며 중복 제거 후 고유 사건 수나 실제 발송 건수와 다르다.

| 출처 | 확인한 범위 | 읽음 / 유효 | 최신 발행 시각 KST | 관측한 주제 |
|---|---|---:|---|---|
| [NIST](https://www.nist.gov/news-events/news/rss.xml) | 기술 연구·표준 | 40 / 40 | 12월 9일 21:00 | 양자 키워드 6건, 보안 키워드 2건 |
| [USDA NASS](https://www.nass.usda.gov/rss/news.xml) | 농업 통계·작황 | 50 / 50 | 12월 8일 14:00 | 농업 23건 |
| [CISA](https://www.cisa.gov/cybersecurity-advisories/all.xml) | 사이버보안 권고 | 30 / 30 | 12월 15일 21:00 | 보안 전용 분류 30건 |
| [EFSA](https://www.efsa.europa.eu/en/press/rss) | 식품 안전·위해 평가 | 10 / 8 | 12월 15일 18:57:27 | 식품 4건 |

공통 수집기는 RSS별 앞 50개까지 읽고 원문 주소·시각·출처·제목을 검사한다. CISA 응답은 기존 크기 제한을 넘겨 이 피드만 압축 해제 후 4,000,000바이트로 조정한 뒤 성공했다. 다른 RSS는 1,000,000바이트로 제한한다. EFSA의 2건은 유효성 검사를 통과하지 않아 집계에서 제외했다. 표의 발행 시각은 수집 시각이 아니다. 기관 발표 사이에 며칠의 간격이 있을 수 있고, 오래된 자료는 당일 새 기사로 집계하지 않는다.

## 기존 공개 RSS 표본

같은 날 별도 조회한 기존 RSS 7곳에서 139건을 읽었다. 아래 수치는 피드 유효성 확인 후 새 분류기를 통과한 분야별 건수다. 양자 2건, 보안 2건이 있었고 식품은 0건이었다. 이 표본에 식품 관련 기사가 없다는 사실로 향후 공급 여부를 단정할 수 없다. 앞의 신규 기관 피드를 보완재로 추가한 이유다.

| 기존 RSS | 읽음 / 유효 | 최신 발행 KST | 양자 | 식품 | 보안 |
|---|---:|---|---:|---:|---:|
| Federal Reserve | 15 / 15 | 12월 10일 04:00 | 0 | 0 | 0 |
| Federal Register · BIS | 14 / 14 | 12월 15일 14:00 | 1 | 0 | 0 |
| AMD IR | 10 / 10 | 12월 9일 06:05 | 0 | 0 | 0 |
| NVIDIA | 20 / 20 | 12월 15일 02:00:57 | 1 | 0 | 0 |
| Sky News Business | 10 / 10 | 12월 15일 21:25 | 0 | 0 | 2 |
| Google Blog | 20 / 20 | 12월 16일 03:00 | 0 | 0 | 0 |
| OpenAI Status | 50 / 50 | 12월 15일 22:48:25 | 0 | 0 | 0 |

## 기존 수집기와 실행 환경

| 적용 범위 | 출처 | 다루는 내용과 제약 |
|---|---|---|
| 웹·Actions | Federal Reserve, Federal Register의 BIS | 통화정책 발표와 수출 규제 문서. 의사록·예고·의견 수렴과 확정 결정을 구분한다. |
| 웹·Actions | AMD IR, NVIDIA Newsroom | 기업 실적·제품·설비 발표. 다른 반도체 기업의 발표까지 포괄하지 않는다. |
| 웹·Actions | Google Blog, OpenAI Status, Sky News Business | 기업 발표, 서비스 장애, 일반 경제 보도. Sky는 2차 출처로 취급한다. |
| 웹 | Google Developers, GDELT DOC | 기술 공지와 최근 하루 영어 기사 최대 75건을 고정 검색어로 조회한다. 단순 개발 안내는 선별 과정에서 제외한다. GDELT의 발견 시각은 트렌드 계산에만 대신 쓸 수 있고 실제 발행 시각은 미확인으로 남긴다. |
| Actions | GitHub Advisory Database | 검토된 pip 보안 공지 최대 30건. 철회 공지와 단순 패키지 업데이트를 제외한다. |
| Actions | SEC EDGAR, Quotelinks | 설정된 기업의 8-K Item 2.02 실적 발표 공시. 직접 수집 실패·보류 시 예비 출처의 최근 8-K 20건을 살핀다. 성공 후 종목별 1시간 대기하며 일 단위 갱신 지연으로 6시간 발송 범위를 넘길 수 있다. |

**연준 원문 확인** · [2025년 9월 17일](https://www.federalreserve.gov/newsevents/pressreleases/monetary20250917a.htm)과 [10월 29일](https://www.federalreserve.gov/newsevents/pressreleases/monetary20251029a.htm) 성명에서 결정 문구 추출을 확인했다. 실제 RSS 처리에서는 발행 후 12시간 이내인 공식 FOMC 성명 최대 한 건을 확인한다. 연준의 지정 HTTPS 경로만 허용하며 리디렉션을 거부한다. 연결·읽기 시간과 본문 크기(512,000바이트)를 제한하고 프로세스 안에서 한 시간 단위로 추출 결과를 캐시한다. 결정 문구가 없거나 상충하면 제목만 유지하고 방향 추정을 보류한다.

**관측 한계** · 공개 RSS 11곳과 성명 2건을 확인했다. GDELT, Google Developers, GitHub Advisory, SEC와 Quotelinks의 실시간 가용성은 이번 표본에서 제외했다. 실제 GitHub 실행기·운영 웹에서의 접근성, 연속 가동 중 지연·호출 제한·장애율, 단체방 전달은 이번 실측으로 확인할 수 없다.

## 갱신과 실패 처리

- 열린 라이브 웹은 10분 간격으로 트렌드를 갱신한다. 수동 재조회는 출처별 최소 5분 간격이다. 동시 요청은 웹 프로세스 잠금과 SQLite 예약으로 합친다. 실패하거나 빈 응답이면 이전 기사를 유지한다. 정상 빈 응답도 관측 기록에 포함하고 실패한 요청은 제외한다.
- 웹은 관심 설정과 점수 필터를 적용하기 전에 최근 60분과 직전 60분의 고유 사건 수를 비교한다. 양쪽의 성공 출처 집합이 다르거나 비어 있으면 증감을 보류한다. 마지막 성공 후 20분 이상 지연되거나 일부 출처가 실패하면 상태를 함께 표시한다. 화살표는 기사에서 확인한 사건 수의 증감이다.
- Actions는 출처별 결과를 구분한다. HTTP 403·429 이후 같은 묶음의 남은 요청은 보류할 수 있다. 한 출처의 실패만으로 다른 피드의 수집을 중단하지 않는다. 프로그램이 성공해도 실제 발송 건수는 별도 확인해야 한다.

## 이용 범위와 구현

신규 공식 RSS 4개에서는 제목·발행 시각·출처·원문 링크만 사용한다. 보도자료 전문·이미지·로고를 재게시하지 않는다. CISA 공지도 제목과 원문 링크를 중심으로 안내한다. 공개 RSS 제공만으로 포괄적인 재배포 권한을 전제하지 않는다. 단체방이나 외부 공개 범위를 넓히기 전에 개별 자료와 제3자 저작물의 이용 조건을 확인한다.

- [NIST RSS 안내](https://www.nist.gov/pao/nist-rss-feeds)와 [저작권·면책 안내](https://www.nist.gov/copyrights-disclaimers)
- [USDA NASS 뉴스 배포 안내](https://data.nass.usda.gov/Newsroom/Syndication/News/index.php)와 [USDA 국립농업도서관 자료 안내](https://www.nal.usda.gov/programs/speccoll)
- [EFSA RSS 안내](https://www.efsa.europa.eu/en/rss)와 [법적 고지](https://www.efsa.europa.eu/en/legalnotice)
- [Quotelinks 이용 약관](https://www.quotelinks.com/tos.html)의 개인 비상업적 이용·재배포 제한 및 예외

구현은 [공식 출처와 링크 범위](../src/briefing/public_feeds.py), [공통 RSS 수집과 Actions 추가 출처](../src/alerts/sources.py), [연준 결정 추출](../src/analysis/fed_statement.py), [웹 수집](../src/briefing/feeds.py), [웹 트렌드](../src/briefing/trends.py)에서 확인할 수 있다.
