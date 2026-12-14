"""호출별 집계에는 모델 입력, 응답, 개인 설정을 넣지 않는다."""

from contextlib import contextmanager
from contextvars import ContextVar
from math import isfinite
from os import getenv

_current = ContextVar("usage", default=None)


@contextmanager
def measure():
    row = {
        "calls": 0,
        "tokens": 0,
        "cache_hits": 0,
        "mock": 0,
        "estimated_usd": 0.0,
        "tools": [],
    }
    token = _current.set(row)
    try:
        yield row
    finally:
        _current.reset(token)


def tool(name):
    row = _current.get()
    if row is not None and name not in row["tools"]:
        row["tools"].append(name)


def generation(provider, model, kind):
    row = _current.get()
    if row is None:
        return
    row.update(provider=provider, model=model)
    row[kind] += 1
    if kind == "calls":
        if row.get("pending"):
            row["incomplete"] = True
        row["pending"] = True


def received(total, prompt):
    row = _current.get()
    if row is None:
        return
    row.pop("pending", None)
    if total is None:
        row["incomplete"] = True
    row["tokens"] += total or 0
    try:
        a, b = [
            float(getenv("LLM_" + k + "_USD_PER_MILLION", ""))
            for k in ("INPUT", "OUTPUT")
        ]
        if not all(isfinite(x) and x >= 0 for x in (a, b)) or not 0 <= prompt <= total:
            raise ValueError()
        row["estimated_usd"] += (prompt * a + (total - prompt) * b) / 1e6
    except (ValueError, TypeError):
        row["estimated_usd"] = None


def finish(row):
    if row.pop("pending", False):
        row["incomplete"] = True
    if row.get("incomplete"):
        row["estimated_usd"] = None


def totals(rows):
    result = {
        key: sum(r[key] for r in rows)
        for key in ("calls", "tokens", "cache_hits", "mock")
    }
    result["estimated_usd"] = (
        None
        if any(r.get("estimated_usd") is None for r in rows)
        else sum(r["estimated_usd"] for r in rows)
    )
    result["incomplete"] = any(r.get("incomplete") for r in rows)
    return result
