"""기술명에 붙은 명시적인 영향 범위만 PEP 440 비교식으로 변환한다."""

import re

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import InvalidVersion

NUM = r"\d+(?:\.\d+){0,3}(?![\w*+-]|\.\w)"
OP = rf"(?:==|!=|>=|<=|>|<|~=)\s*{NUM}"
RANGE = re.compile(rf"\s*(?:versions?\s*)?({OP}(?:\s*,\s*{OP})*)", re.IGNORECASE)
BEFORE = re.compile(
    rf"\s*(?:versions?\s+)?(?:before|earlier than|prior to)\s+v?({NUM})", re.IGNORECASE
)
AFTER = re.compile(
    rf"\s*(?:versions?\s+)?v?({NUM})\s*(and below\b|미만|이하|이상|초과|이전\s*버전)",
    re.IGNORECASE,
)
OPS = {
    "미만": "<",
    "이하": "<=",
    "이상": ">=",
    "초과": ">",
    "이전버전": "<",
    "andbelow": "<=",
}
FIXED = re.compile(
    r"(?:fixed|patched|resolved|released|upgrad(?:e|ed))\s*(?:in|to|version)?\s*$|(?:수정|출시|해결)\s*버전\s*$",
    re.IGNORECASE,
)


def condition(prefix, tail):
    if FIXED.search(prefix):
        return ""
    if m := RANGE.match(tail):
        spec = re.sub(r"\s+", "", m[1])
    elif m := BEFORE.match(tail):
        spec = "<" + m[1]
    elif m := AFTER.match(tail):
        spec = OPS[re.sub(r"\s+", "", m[2].lower())] + m[1]
    else:
        return ""
    if re.match(
        r"\s*(?:[,/]\s*[<>=!~]|\|\||or\b|또는|(?:에서\s*)?(?:수정|출시|해결)|(?:is\s+)?(?:fixed|patched|released)\b)",
        tail[m.end() :],
        re.IGNORECASE,
    ):
        return ""
    return spec


def compare(spec, version):
    if not version or not spec:
        return None
    try:
        return SpecifierSet(spec).contains(version)
    except (InvalidSpecifier, InvalidVersion):
        return None
