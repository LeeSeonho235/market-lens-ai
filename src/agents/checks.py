"""검증 에이전트의 결정론적 체크 C1~C9 (PLAN §9.2 + 피드백 반영).

C1 원시 숫자: 자리표시자·날짜·제품명/공시명·지수명·기간(1/5/20거래일) 외의 숫자가 있으면 위반.
    H20, H200, A100, MI325X, 8-K, 10-Q, S&P 500 같은 이름은 숫자로 보지 않는다(오탐 방지).
C2 존재하지 않는 F/S ID 인용
C3 근거(refs) 없는 요인·시나리오
C4 신뢰도 과장(코드 라벨보다 높음)
C5 기저율과 반대 방향인데 근거 없음
C6 겹침 비율이 높은데 언급 없음
C7 반례가 있는데 하나도 언급 안 함
C8 유사 사건에 미래 정보 포함(있으면 버그)
C9 표본 부족(n < MIN_SAMPLE)
"""
from __future__ import annotations

import re

import config
from src.analysis.event_study import LABEL_RANK

PLACEHOLDER = re.compile(r"\[(?:F|S)\d+\]")
ID_IN_TEXT = re.compile(r"\[((?:F|S)\d+)\]")

# 숫자 검사 전에 지우는 패턴(순서 중요)
_REMOVE = [
    r"\d{4}\s*[-./]\s*\d{1,2}\s*[-./]\s*\d{1,2}",                 # 2025-04-15
    r"\d{4}\s*년(?:\s*\d{1,2}\s*월)?(?:\s*\d{1,2}\s*일)?",        # 2025년 4월 15일
    r"\d{1,2}\s*월(?:\s*\d{1,2}\s*일)?",                          # 4월 15일
    r"(?<!\d)\d{1,2}/\d{1,2}(?!\d)",                              # 11/16
    r"(?<!\d)(?:19|20)\d{2}(?!\d)",                               # 단독 연도
    r"S&P\s?500", r"나스닥\s?100", r"Nasdaq[- ]?100", r"Russell\s?2000", r"다우\s?30",
    r"(?<!\d)[1-4]\s*분기", r"(?<!\d)[1-4]Q(?![A-Za-z])",
    r"(?<![\d.])1\s*[·/,]\s*5\s*[·/,]\s*20\s*(?:거래일|영업일|일)?",  # 1·5·20거래일
    r"(?<![\d.])(?:1|5|20)\s*(?:거래일|영업일|일간|일)",           # 5거래일, 20일
    r"(?<![\d.])(?:90|95)\s*%\s*(?:신뢰구간|CI|구간)",              # 방법론 상수(90% 신뢰구간)
]
_REMOVE_RE = [re.compile(p) for p in _REMOVE]

# 앞이 영문자·숫자·소수점이거나 '영문자-' / '영문자+' 이면 제외(H20, COVID-19, T+5)
# 뒤가 (공백)(-)영문자·숫자이면 제외(8-K, 10-Q, 3nm 같은 단위 붙은 이름)
NUMBER = re.compile(
    r"(?<![A-Za-z0-9.])(?<![A-Za-z][+\-])"
    r"\d+(?:[.,]\d+)?\s*(?:%p|%|bp)?"
    r"(?!\s*-?[A-Za-z0-9])"
)


# 영어 단위 표기(15 percent, 25 basis points)는 위 규칙의 '뒤에 영문자' 예외에 걸리므로 따로 잡는다
WORD_UNIT = re.compile(r"(?<![A-Za-z0-9.])\d+(?:[.,]\d+)?\s*(?:percent|pct|per cent|basis points?|bps)\b",
                       re.IGNORECASE)


def find_raw_numbers(text: str) -> list[str]:
    if not text:
        return []
    t = PLACEHOLDER.sub(" ", text)
    for rx in _REMOVE_RE:
        t = rx.sub(" ", t)
    found = [m.group(0).strip() for m in WORD_UNIT.finditer(t)]
    t = WORD_UNIT.sub(" ", t)
    return found + [m.group(0).strip() for m in NUMBER.finditer(t)]


def sanitize_numbers(text: str) -> tuple[str, int]:
    """비교용 LLM 텍스트(반론 등)에서 원시 숫자를 지운다. 바꾼 개수도 돌려준다."""
    found = find_raw_numbers(text)
    out = text
    for f in sorted(set(found), key=len, reverse=True):
        out = re.sub(r"(?<![A-Za-z0-9.\[])" + re.escape(f) + r"(?![A-Za-z0-9\]])", "(수치 생략)", out)
    return out, len(found)


def _norm_ref(r: str) -> str:
    return r.strip().strip("[]").upper()


def forecast_texts(fc: dict) -> list[tuple[str, str]]:
    """(위치, 텍스트) 목록."""
    out = [("base_rate_text", fc.get("base_rate_text", ""))]
    for i, it in enumerate(fc.get("bull_factors", [])):
        out.append((f"bull_factors[{i}]", it.get("text", "")))
    for i, it in enumerate(fc.get("bear_factors", [])):
        out.append((f"bear_factors[{i}]", it.get("text", "")))
    for i, sc in enumerate(fc.get("scenarios", [])):
        out.append((f"scenarios[{i}].condition", sc.get("condition", "")))
        out.append((f"scenarios[{i}].tendency", sc.get("tendency", "")))
    out.append(("lean_reason", (fc.get("lean_reason") or {}).get("text", "")))
    return out


def all_refs(fc: dict) -> set[str]:
    refs = set()
    for _, t in forecast_texts(fc):
        refs |= {m.upper() for m in ID_IN_TEXT.findall(t)}
    for k in ("bull_factors", "bear_factors", "scenarios"):
        for it in fc.get(k, []):
            refs |= {_norm_ref(r) for r in it.get("refs", [])}
    refs |= {_norm_ref(r) for r in (fc.get("lean_reason") or {}).get("refs", [])}
    return {r for r in refs if r}


def check_forecast(fc: dict, ctx: dict) -> list[dict]:
    """ctx: fact_ids, source_ids, code_label, base_lean, overlap_share, overlap_fact,
    counterexample_ids"""
    issues: list[dict] = []
    # C1
    for where, text in forecast_texts(fc):
        nums = find_raw_numbers(text)
        if nums:
            issues.append({"code": "C1", "detail": f"{where}에 원시 숫자 {nums} — [F#]로 바꿔야 함"})
    # C2
    known = set(ctx.get("fact_ids", [])) | set(ctx.get("source_ids", []))
    unknown = sorted(r for r in all_refs(fc) if r not in known)
    if unknown:
        issues.append({"code": "C2", "detail": f"존재하지 않는 ID 인용: {unknown}"})
    # C3
    for k in ("bull_factors", "bear_factors", "scenarios"):
        for i, it in enumerate(fc.get(k, [])):
            text_refs = ID_IN_TEXT.findall(it.get("text", "") + it.get("condition", "") + it.get("tendency", ""))
            if not it.get("refs") and not text_refs:
                issues.append({"code": "C3", "detail": f"{k}[{i}]에 근거 ID 없음"})
    # C4
    code_label = ctx.get("code_label")
    if code_label and LABEL_RANK.get(fc.get("confidence"), 9) > LABEL_RANK.get(code_label, 0):
        issues.append({"code": "C4", "detail": f"신뢰도 '{fc.get('confidence')}' > 코드 라벨 '{code_label}'"})
    # C5
    base = ctx.get("base_lean", "중립")
    lean = fc.get("lean")
    contradicts = (base in ("상승", "하락") and lean in ("상승", "하락") and lean != base) or \
                  (base == "중립" and lean in ("상승", "하락"))
    if contradicts and not (fc.get("lean_reason") or {}).get("refs"):
        issues.append({"code": "C5", "detail": f"기저율 '{base}'와 다른 lean '{lean}'인데 근거 ID 없음"})
    # C6
    if ctx.get("overlap_share", 0) > config.OVERLAP_ALERT:
        of = ctx.get("overlap_fact")
        if of and of not in all_refs(fc):
            issues.append({"code": "C6", "detail": f"겹침 비율이 높음({of})인데 언급 없음"})
    # C7
    cex = set(ctx.get("counterexample_ids", []))
    if cex and not (cex & set(fc.get("counterexamples_mentioned", []))):
        issues.append({"code": "C7", "detail": f"반례 {len(cex)}건이 있는데 하나도 언급하지 않음"})
    return issues


def check_sample(n: int, future_ids: list[str]) -> list[dict]:
    issues = []
    if future_ids:
        issues.append({"code": "C8", "detail": f"질의 시점 이후 사건 포함: {future_ids}"})
    if n < config.MIN_SAMPLE:
        issues.append({"code": "C9", "detail": f"표본 {n}건 < {config.MIN_SAMPLE}건"})
    return issues


CHECK_NAMES = {
    "C1": "원시 숫자", "C2": "없는 ID 인용", "C3": "근거 없는 항목", "C4": "신뢰도 과장",
    "C5": "근거 없는 역방향 판단", "C6": "겹침 미언급", "C7": "반례 미언급",
    "C8": "미래 정보", "C9": "표본 부족", "LLM": "LLM 반론(중대)",
}
