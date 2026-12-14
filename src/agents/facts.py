"""Fact 레지스트리: 코드가 계산한 숫자에 F1, F2... ID를 붙인다.

LLM은 숫자를 직접 쓰지 않고 [F3] 처럼 ID로만 인용한다. 보고서를 만들 때 ID를 실제 값으로 바꾼다.
ID 순서는 항상 같은 순서로 붙여서, 같은 입력이면 같은 프롬프트가 나온다(데모 캐시 적중).
"""
from __future__ import annotations

import math


def fmt_pct(x: float, signed: bool = True, digits: int = 2) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "N/A"
    v = x * 100
    if abs(v) < 0.5 * 10 ** (-digits):
        v = 0.0  # -0.00% 방지
    return f"{v:+.{digits}f}%" if signed else f"{v:.{digits}f}%"


def fmt_num(x: float, digits: int = 2, suffix: str = "") -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "N/A"
    return f"{x:.{digits}f}{suffix}"


class FactRegistry:
    def __init__(self, facts: dict | None = None) -> None:
        self.facts: dict[str, dict] = dict(facts or {})

    def add(self, key: str, label: str, value, display: str, unit: str = "", calc: str = "",
            event_ids: list[str] | None = None) -> str:
        """key는 내부 이름(같은 key면 덮어씀). 반환값은 F-ID."""
        for fid, f in self.facts.items():
            if f["key"] == key:
                f.update(label=label, value=value, display=display, unit=unit, calc=calc,
                         event_ids=event_ids or [])
                return fid
        fid = f"F{len(self.facts) + 1}"
        v = None if (isinstance(value, float) and math.isnan(value)) else value
        self.facts[fid] = {"id": fid, "key": key, "label": label, "value": v, "display": display,
                           "unit": unit, "calc": calc, "event_ids": event_ids or []}
        return fid

    def id_of(self, key: str) -> str | None:
        for fid, f in self.facts.items():
            if f["key"] == key:
                return fid
        return None

    def table_text(self) -> str:
        """프롬프트용 표. 순서 고정."""
        lines = ["ID | 항목 | 값"]
        for fid in sorted(self.facts, key=lambda s: int(s[1:])):
            f = self.facts[fid]
            lines.append(f"{fid} | {f['label']} | {f['display']}")
        return "\n".join(lines)

    def to_dict(self) -> dict:
        return self.facts
