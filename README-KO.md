# MARKET LENS AI v2.4 적용과 복구

이 묶음은 [GitHub main 기준 커밋](https://github.com/LeeSeonho235/market-lens-ai/commit/a8c1a0638dc20fd58aea480008ebddb1f0f8509c)에 적용하는 변경분입니다. 새 파일 12개, 수정 39개, 삭제 6개입니다. 전체 소스·시장 DB·운영 환경 설정은 포함하지 않습니다.

**패치와 변경 ZIP 중 한 가지 방법만 사용하세요.** 외부 전달 묶음을 먼저 풀고 실제 작업 복사본과 같은 상위 폴더에 `MARKET-LENS-v2.4` 폴더를 두면 아래 상대 경로를 그대로 쓸 수 있습니다. 팀원이 작업 중인 폴더는 그대로 두고 깨끗한 로컬 복사본을 사용하세요.

## 1. Git patch 권장

저장소 루트에서 `git rev-parse HEAD`로 위 기준 SHA를, `git status --short`로 변경 사항이 없는지 확인하세요. 기준이 다르거나 검사에 실패하면 덮어쓰지 말고 새 변경과 충돌하는 파일부터 검토하세요.

```powershell
git apply --check ../MARKET-LENS-v2.4/market-lens-v2.4.patch
git apply ../MARKET-LENS-v2.4/market-lens-v2.4.patch
git status --short
```

두 번째 명령은 첫 검사 성공 후에 실행하세요. 바이너리 삭제와 신규 파일도 패치에 들어 있습니다. 커밋이나 배포가 이루어지지 않습니다.

**복구**  적용 후 추가로 편집한 내용은 먼저 따로 보관하세요. 같은 작업 복사본에서 역방향 검사가 성공했을 때만 두 번째 명령을 실행하세요.

```powershell
git apply --reverse --check ../MARKET-LENS-v2.4/market-lens-v2.4.patch
git apply --reverse ../MARKET-LENS-v2.4/market-lens-v2.4.patch
git status --short
```

## 2. 변경 파일 ZIP

원본 복사본을 별도로 두세요. `market-lens-v2.4-changes.zip`을 임시 폴더에 풀고 `app.py`가 저장소 루트에 오도록 51개 파일을 동일 경로에 복사하세요. [삭제 목록](deleted-files.txt)의 여섯 경로만 작업 복사본에서 제거하세요. [변경 목록](changes.txt)의 A가 신규, M이 수정, D가 삭제입니다. 복구할 때에는 A 항목을 제외하고 M과 D 경로를 보관해 둔 원본에서 복원하세요. 개인 설정과 데이터 폴더는 복사하거나 삭제할 필요가 없습니다.

## 3. 가장 짧은 로컬 확인 방법

저장소의 Python 3.12 가상환경에서 `requirements-lock.txt` 의존성이 준비된 상태를 가정합니다. `python scripts/offline_demo.py`를 실행하면 저장된 DB의 임시 복사본과 모의 응답을 사용합니다. [로컬 화면](http://127.0.0.1:8501)을 열고 홈의 **영향과 과거 반응 보기**에서 TSLA를 선택하세요. 5거래일 상세에서 발표일을 고르고 원문 버튼과 표의 제외 사유를 확인할 수 있습니다. 관심 목록에서 TSLA가 빠져 있다면 별도의 데모 복사본에서만 관심 종목을 설정하세요. 종료는 Ctrl+C입니다.

화면 위의 예시 트렌드에서 한 분야를 누르고 필터를 해제해 보세요. 추적 종목과 무관한 뉴스도 볼 수 있습니다. 검증용 모의 메시지는 [단건](telegram_single.md)과 [아침](telegram_morning.md)에 있습니다. 실제 봇 실행이나 GitHub 설정 변경은 필요하지 않습니다.

## 4. 동봉 자료

- [검증 결과와 제한](verification.md), [점수 비교](score_comparison.md), [출처별 실측](feeds.md)
- [전체 화면 목록](screenshots.md), [PC 홈](screens/overview-1440.png), [모바일 홈](screens/overview-390.png), [모바일 차트](screens/history-chart-390.png), [모바일 수익률 표](screens/table-390.png)
- `verify_minimal.py`는 알림 워크플로 최소 패키지 환경에서 저장소 루트를 현재 경로로 두고 실행하는 오프라인 검산 스크립트입니다. `compare_scores.py`는 두 코드 복사본으로 11개 모의 입력을 비교합니다. 둘 다 전달용 보조 자료입니다.
- `SHA256SUMS.txt`에는 함께 전달한 파일들의 무결성 확인값을 기록했습니다.
