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
    rows, status = sources.collect()
    summary(f"### {mode} · {now:%Y-%m-%d %H:%M} KST")
    summary(
        " / ".join(
            f"{name} {n if n is not None else '실패'}" for name, n in status.items()
        )
    )
    if not any(n is not None for n in status.values()):
        summary("모든 출처 수집 실패")
        return 1
    stamp = int(now.timestamp())
    hist = (
        History(started=stamp, checked=stamp)
        if dry
        else History.restore(HISTORY, stamp)
    )
    try:
        report = process(rows, settings, hist, now, None if dry else deliver)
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
        "--mode", choices=["dry-run", "test", "monitor"], default="dry-run"
    )
    args = cli.parse_args()
    try:
        return run(args.mode)
    except Exception:  # noqa: BLE001 — 외부 라이브러리 오류에 요청 정보를 노출하지 않는다.
        print("알림 처리 오류 · 설정, 캐시 및 피드 형식을 확인하세요.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
