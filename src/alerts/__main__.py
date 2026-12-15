"""python -m src.alerts 는 기본적으로 무전송·무저장 점검이다."""

import argparse
import os
from datetime import datetime

import config
from src.alerts import sources, telegram
from src.alerts.monitor import History, process
from src.alerts.settings import KST, Settings

HISTORY = config.ROOT / "data/.local/alerts-v1.json"


def summary(text):
    # 외부 기사·설정값·예외 원문은 공개 로그와 실행 요약에 쓰지 않는다.
    print(text)
    if path := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as out:
            print(text, file=out)


def run(mode):
    now = datetime.now(KST)
    dry = mode == "dry-run"
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    if not dry and not telegram.credentials_valid(token, chat_id):
        summary("Telegram Secrets 두 항목의 등록 여부와 형식을 확인하세요.")
        return 1

    def deliver(message):
        return telegram.send(message, token, chat_id)

    if mode == "test":
        ok = deliver(telegram.test_message(now))
        summary("연결 테스트 성공" if ok else "연결 테스트 실패")
        return int(not ok)

    try:
        settings = Settings.model_validate_json(os.getenv("NEWS_SETTINGS") or "{}")
    except ValueError:
        summary("NEWS_SETTINGS JSON의 항목명, 자료형과 범위를 확인하세요.")
        return 1
    # 양수인 개인 대화에서만 보유·관심 구분을 허용한다.
    private = chat_id.isdecimal() and not dry
    stamp = int(now.timestamp())
    if mode == "sample":
        # 시연용: 기록과 무관하게 최근 관련 뉴스 1건을 바로 보낸다.
        from src.alerts import ranking
        from src.alerts.monitor import public_rows, ranked

        rows, _ = sources.collect(backup_checked={})
        cards = ranked(public_rows(rows, stamp, 0), settings, ranking.inventory(), now)
        if not cards:
            summary("최근 12시간 관련 뉴스 없음")
            return 0
        ok = deliver(
            telegram.alert(cards[0][0], settings, private=private, sample=True)
        )
        summary("샘플 뉴스 전송 성공" if ok else "샘플 뉴스 전송 실패")
        return int(not ok)
    hist = (
        History(started=stamp, checked=stamp)
        if dry
        else History.restore(HISTORY, stamp)
    )
    trigger = {
        "schedule": "예약 실행 (schedule)",
        "workflow_dispatch": "외부 API 또는 직접 실행 (workflow_dispatch)",
        "push": "워크플로 변경 점검 (push)",
    }.get(os.getenv("GITHUB_EVENT_NAME"), "로컬 실행")
    summary(f"### {mode} · {trigger} · {now:%Y-%m-%d %H:%M} KST")
    if not dry and hist.checked < stamp:
        gap = (stamp - hist.checked) // 60
        summary(f"직전 monitor 실행 이후 {gap}분 경과")
        if gap >= 30:
            summary(
                "실행 간격이 30분 이상입니다. Actions의 schedule 기록을 확인하세요."
            )
    rows, status = sources.collect(backup_checked=hist.backup_checked)
    summary(
        " / ".join(
            f"{name} {n if n is not None else '실패'}" for name, n in status.items()
        )
    )
    if any(name.startswith("Quotelinks ") for name in status):
        summary(
            "SEC 직접 수집에 문제가 있습니다. Quotelinks는 하루 한 번 갱신되어 최신 공시가 늦을 수 있습니다."
        )
    if not any(isinstance(n, int) for n in status.values()):
        summary("모든 출처 수집 실패")
        return 1
    try:
        report = process(
            rows, settings, hist, now, None if dry else deliver, private=private
        )
    finally:
        if not dry:
            hist.save(HISTORY)
            if output := os.getenv("GITHUB_OUTPUT"):
                with open(output, "a", encoding="utf-8") as out:
                    print("changed=true", file=out)
    if report.cold and not dry:
        summary("기준 시각 설정 완료 · 이전 기사 전송 생략")
    summary(
        f"피드 {len(rows)}건 · 최근 관련 사건 {report.related}건 · 이번 알림 대상 {report.eligible}건"
        f" · 전송 성공 {report.sent}건 · 브리핑 전송 {int(report.digest_sent)}건"
    )
    if report.failed:
        summary("Telegram 전송 실패 · 실패한 항목은 성공으로 기록하지 않았습니다.")
    return int(report.failed)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument(
        "--mode", choices=["dry-run", "test", "monitor", "sample"], default="dry-run"
    )
    args = cli.parse_args()
    try:
        return run(args.mode)
    except Exception:  # noqa: BLE001 — 외부 라이브러리 오류에 요청 정보를 노출하지 않는다.
        print("알림 처리 오류 · 설정, 캐시 및 피드 형식을 확인하세요.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
