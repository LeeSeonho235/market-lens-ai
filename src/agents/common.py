"""노드들이 같이 쓰는 도우미."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

PROMPT_DIR = Path(__file__).resolve().parent / "prompts"

TYPE_KO = {"earnings": "실적 발표", "fomc": "FOMC 기준금리 결정", "export_control": "반도체 수출 규제",
           "out_of_scope": "분석 범위 밖"}
DIR_KO = {"tighten": "강화", "ease": "완화"}
ACTION_KO = {"hike": "인상", "cut": "인하", "hold": "동결"}
SURPRISE_KO = {"beat": "예상 상회", "miss": "예상 하회", "inline": "예상 부합", "unknown": "미상"}
SCOPE_KO = {"chips": "AI 칩", "equipment": "장비·HBM", "entity": "기업 지정(Entity)",
            "remote_access": "원격 접속·데이터센터"}


@lru_cache(maxsize=None)
def load_prompt(name: str) -> str:
    return (PROMPT_DIR / f"{name}.md").read_text(encoding="utf-8").strip()


def dumps(obj) -> str:
    """프롬프트에 넣는 JSON은 항상 키 정렬(같은 입력 → 같은 문자열)."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def attrs_ko(event_type: str, attrs: dict) -> str:
    a = attrs or {}
    if event_type == "export_control":
        named = ",".join(a.get("named_tickers") or []) or "없음"
        return (f"방향={DIR_KO.get(a.get('direction'), '미상')}, 범위={SCOPE_KO.get(a.get('scope'), '미상')}, "
                f"직접 언급 종목={named}")
    if event_type == "fomc":
        return f"결정={ACTION_KO.get(a.get('action'), '미상')}, 국면={a.get('cycle_position', '미상')}"
    if event_type == "earnings":
        return f"EPS 서프라이즈={SURPRISE_KO.get(a.get('surprise_class'), '미상')}"
    return ""


def numberless_label(event_type: str, attrs: dict, title: str) -> str:
    """프롬프트용 사건 이름. 숫자를 빼서 LLM이 원시 숫자를 베끼지 않게 한다."""
    a = attrs or {}
    if event_type == "fomc":
        return f"FOMC 금리 {ACTION_KO.get(a.get('action'), '')}"
    if event_type == "earnings":
        return f"실적 발표({SURPRISE_KO.get(a.get('surprise_class'), '미상')})"
    t = title.replace("[수출 규제 강화] ", "").replace("[수출 규제 완화] ", "")
    return f"수출 규제 {DIR_KO.get(a.get('direction'), '')}: {t}"


def badge_value(event_type: str, attrs: dict) -> str:
    a = attrs or {}
    if event_type == "export_control":
        return a.get("direction", "")
    if event_type == "fomc":
        return a.get("action", "")
    return a.get("surprise_class", "")
