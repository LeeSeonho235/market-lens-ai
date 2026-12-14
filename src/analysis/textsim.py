"""가벼운 텍스트 유사도: 문자 3-gram 빈도 벡터 + 코사인.

사건이 수백 건이고 텍스트 비중이 0.3이라 임베딩 모델·벡터 DB 없이 충분하다(피드백 반영).
외부 모델 다운로드가 없어서 오프라인에서도 같은 결과가 나온다.
"""
from __future__ import annotations

import math
import re
from collections import Counter


def text_vector(text: str, n: int = 3) -> Counter:
    t = re.sub(r"\s+", " ", (text or "").lower()).strip()
    t = f" {t} "
    return Counter(t[i:i + n] for i in range(max(len(t) - n + 1, 0)))


def cosine(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    common = set(a) & set(b)
    num = sum(a[k] * b[k] for k in common)
    den = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return float(num / den) if den else 0.0


def similarity(a: str, b: str) -> float:
    return cosine(text_vector(a), text_vector(b))
