# v2.4 검토 기준

[기준 소스 조사](RESEARCH.md)와 [공개 자료 조사](SOURCES.md)는 이전 버전의 기록을 포함한다. v2.4는 `a8c1a0638dc20fd58aea480008ebddb1f0f8509c`에서 출발했다.

|기능|주요 경로|확인할 기준|
|---|---|---|
|섹터 브리핑|`src/briefing/sectors.py`, `pipeline.py`, `src/ui/briefing.py`|확인한 사실과 가정, 직접 언급과 간접 경로를 구분한다. 관련 근거가 없는 관심 종목을 연결하지 않는다.|
|과거 반응|`src/analysis/reactions.py`, `reaction_evidence.py`, `src/data/calendar.py`|방향·종목·세부 조건을 먼저 대조한다. 가격 검산과 중복·미완료·무효 구간 제외를 기간별로 검증한다.|
|뉴스 트렌드|`src/briefing/trends.py`, `storage.py`, `src/ui/trend_bar.py`|관심사 필터 전에 고유 사건을 집계한다. 두 구간 공백, 오래된 자료, 부분 장애와 선택·해제를 확인한다.|
|모의 Telegram|`src/alerts/`|웹과 대표 수치를 대조한다. 유료 모델이나 운영 수신처 없이 단건·08시 메시지와 DB 장애 시 기사 유지를 검사한다.|
|금융 안전|`src/agents/`, `src/analysis/`|C1~C9, 반대 근거, 미래 정보 차단, 재작성과 재검색 한도 및 보류 단계를 유지한다.|
|화면과 관측|`app.py`, `src/ui/`|PC와 작은 화면의 날짜 선택·표·차트·빈 상태를 점검한다. 실제 기록과 시연·미실행 단계를 구분한다.|
|전달|독립 복사본|변경 파일과 삭제 목록을 제공하고 기준 커밋에 Git 패치를 적용해 결과를 대조한다.|

구체적인 검산 방법은 [검증 기록](VERIFICATION.md), 해석상의 주의점은 [한계](KNOWN_LIMITATIONS.md)에서 확인한다.
