"""Run from either machine with --before and --after pointing at two code copies."""

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from datetime import datetime

HERE = Path(__file__).resolve().parent
KEYWORDS = ("AI", "반도체", "금리", "OpenAI", "보안", "양자컴퓨팅", "밀", "Pandas")
# Hypothetical score fixtures only. No real URL, external body or Telegram payload.
CASES = [
    ("관심 종목 실적", "Tesla reports quarterly results", {}),
    ("금리 결정", "Federal Reserve cuts interest rates by 25 basis points", {"provider": "fed"}),
    ("규제 강화", "US tightens AI chip export controls", {"provider": "bis"}),
    ("관심 밖 종목", "Apple reports quarterly results", {}),
    ("일반 패키지", "Pandas 3.0.0 release", {"package": "Pandas", "tag": "3.0.0", "provider": "github"}),
    ("투자 계획", "AI 데이터센터 증설 계획 발표", {}),
    ("양자 연구", "양자컴퓨팅 오류정정 연구 성과 발표", {}),
    ("고객 피해", "OpenAI 대규모 소프트웨어 보안 사고 및 고객 정보 유출", {}),
    ("원가 부담", "밀 가격 상승", {}),
    ("서비스 장애", "OpenAI API widespread outage", {"provider": "openai_status"}),
    ("사전 전망", "Tesla earnings preview", {}),
]


def evaluate(phase):
    # Work inside a code copy. Keep source imports, caches and the old code scan isolated.
    if Path(".env").exists():
        raise RuntimeError("Use a clean copy without a .env file.")
    sys.path.insert(0, str(Path.cwd()))

    def deny(*args, **kwargs):
        raise AssertionError("Offline evaluation only")

    socket.socket.connect = deny
    from src.alerts import ranking
    from src.alerts.settings import KST, Settings

    settings = Settings(tickers=("TSLA",), holdings=(), minimum=80, morning=True, keywords=KEYWORDS)
    now = datetime(2026, 12, 16, 12, tzinfo=KST)
    if phase == "before":
        inventory = ranking.inventory()
    result = []
    for n, (_, title, overrides) in enumerate(CASES):
        item = dict(
            title=title,
            summary="",
            source="가상 점수 검산",
            official=True,
            provider="fixture",
            publisher="example.invalid",
            url=f"https://example.invalid/case/{n}",
            published_at_utc="2026-12-16T02:30:00+00:00",
        ) | overrides
        if phase == "before":
            card = ranking.assess(item, settings, inventory, now)
        else:
            card = ranking.assess(item, settings, now)
        score = None if card is None else card["score"]
        eligible = score is not None and settings.allows(score, now, ordinary=0)
        result.append((score, int(eligible)))
    print(json.dumps(result))


def compare(before, after, output):
    env = {k: os.environ[k] for k in ("PATH", "TEMP", "TMP", "SystemRoot") if k in os.environ}
    env["PYTHONUTF8"] = "1"
    results = []
    for phase, directory in (("before", before), ("after", after)):
        proc = subprocess.run(
            [sys.executable, "-B", str(Path(__file__).resolve()), "--worker", phase],
            cwd=directory, env=env, stdout=subprocess.PIPE, encoding="utf-8", check=True,
        )
        results.append(json.loads(proc.stdout))
    old, new = results
    counts = [sum(flag for _, flag in entries) for entries in results]
    lines = [
        "# 동일 입력 기준 알림 점수 비교",
        "",
        f"가상 기사 {len(CASES)}건을 각각 독립 평가했다. 기준 코드의 대상은 **{counts[0]}건**, 변경 코드의 대상은 **{counts[1]}건**이다.",
        "",
        "기준 커밋은 `a8c1a0638dc20fd58aea480008ebddb1f0f8509c`다. 각 버전의 실제 `ranking.assess` 결과에 `Settings.allows`를 적용했다. "
        "관심 종목 TSLA, 보유 없음, 최소 80점, 모닝 브리핑 켜짐, 12:00 KST, 발행 후 30분, 단일 공식 출처를 가정했다. "
        "섹터 구독은 추가하지 않았다. 버전별 기본 관심어 차이를 제거하기 위해 양쪽에 같은 목록을 입력했다.",
        "",
        "공통 관심어는 " + ", ".join(KEYWORDS) + "다.",
        "",
        "| 유형 | 테스트용 가상 제목 | 이전 점수 | 변경 점수 | 점수 차이 | 이전 대상 | 변경 대상 |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for (name, title, _), (x, a), (y, b) in zip(CASES, old, new, strict=True):
        diff = f"{y - x:+}" if x is not None and y is not None else "—"
        lines.append(f"| {name} | {title} | {x if x is not None else '제외'} | {y if y is not None else '제외'} | {diff} | {a} | {b} |")
    lines += [
        f"| **합계** | | | | | **{counts[0]}** | **{counts[1]}** |",
        "",
        "‘제외’는 알림 후보 단계에서 걸러져 점수가 반환되지 않았다는 뜻이다. 점수 차이는 변경 후에서 이전 값을 뺐다. "
        "대상 수는 각 기사를 별도 실행에서 일일 사용량 0건으로 평가한 합계다. 한 번에 묶어 실행하면 최대 3건 제한이 추가된다. "
        "입력은 모두 모의 기사다. 피드 수집, URL 수신 검증, Telegram 전송, 실제 알림 이력 변경은 수행하지 않았다.",
        "",
        "## 오프라인 재현",
        "",
        "의존성을 설치한 Python 3.12에서 두 버전의 깨끗한 로컬 복사본을 지정한다.",
        "",
        "```text",
        "python compare_scores.py --before <기준_복사본> --after <변경_복사본> --output score_comparison.md",
        "```",
    ]
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--before", type=Path, default=HERE / "baseline")
    parser.add_argument("--after", type=Path, default=HERE.parent / "market-lens-v24")
    parser.add_argument("--output", type=Path, default=HERE / "score_comparison.md")
    parser.add_argument("--worker", choices=("before", "after"))
    args = parser.parse_args()
    if args.worker:
        evaluate(args.worker)
    else:
        compare(args.before, args.after, args.output)
