"""LLM 호출 단일 창구: 공급자(gemini/openai/mock) 추상화 + SQLite 캐시 + 재시도.

캐시 키 = sha256(provider, model, task, system, prompt, schema 이름)
- 프롬프트에는 run_id·현재 시각·순서가 바뀌는 dict 같은 가변 값을 넣지 않는다(피드백 반영).
  그래야 데모 날에도 같은 입력 → 같은 키 → 캐시 적중.
- mode="demo": 캐시만 사용. 없으면 CacheMiss (네트워크 호출 0회)
- mode="live": 캐시 먼저 보고, 없으면 API 호출 후 저장
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from pydantic import BaseModel, ValidationError

import config
from src import db

log = logging.getLogger(__name__)

DEFAULT_MODELS = {"gemini": "gemini-flash-latest", "openai": "", "mock": "mock-v1"}


class CacheMiss(RuntimeError):
    pass


class LLMError(RuntimeError):
    pass


@dataclass
class LLMResult:
    data: dict
    cached: bool
    provider: str
    model: str
    tokens: int | None
    attempts: int


def provider_and_model() -> tuple[str, str]:
    p = config.LLM_PROVIDER
    m = config.LLM_MODEL or DEFAULT_MODELS.get(p, "")
    return p, m


def cache_key(provider: str, model: str, task: str, system: str, prompt: str, schema_name: str) -> str:
    payload = json.dumps([provider, model, task, system, prompt, schema_name], ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _cache_get(key: str) -> dict | None:
    db.init_db()
    row = db.query_one("SELECT response FROM llm_cache WHERE key = ?", (key,))
    return json.loads(row[0]) if row else None


def _cache_put(key: str, provider: str, model: str, task: str, prompt: str, data: dict) -> None:
    db.execute("INSERT OR REPLACE INTO llm_cache VALUES (?,?,?,?,?,?,?)",
               (key, provider, model, task, prompt, json.dumps(data, ensure_ascii=False),
                datetime.now().isoformat(timespec="seconds")))


def _extract_json(text: str) -> dict:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", t, re.S)
        if m:
            return json.loads(m.group(0))
        raise


def _call_gemini(model: str, system: str, prompt: str, schema: type[BaseModel]) -> tuple[str, int | None]:
    if not config.GEMINI_API_KEY:
        raise LLMError(".env에 GEMINI_API_KEY가 없습니다.")
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=config.GEMINI_API_KEY)
    cfg = dict(system_instruction=system, temperature=config.LLM_TEMPERATURE,
               response_mime_type="application/json")
    try:
        resp = client.models.generate_content(
            model=model, contents=prompt,
            config=types.GenerateContentConfig(**cfg, response_json_schema=schema.model_json_schema()))
    except Exception as e:  # 스키마 기능이 안 맞으면 JSON 모드만으로 재시도
        log.warning("Gemini 스키마 모드 실패, JSON 모드로 재시도: %s", e)
        resp = client.models.generate_content(model=model, contents=prompt,
                                              config=types.GenerateContentConfig(**cfg))
    usage = getattr(resp, "usage_metadata", None)
    tokens = getattr(usage, "total_token_count", None) if usage else None
    return resp.text or "", tokens


def _call_openai(model: str, system: str, prompt: str, schema: type[BaseModel]) -> tuple[str, int | None]:
    if not config.OPENAI_API_KEY:
        raise LLMError(".env에 OPENAI_API_KEY가 없습니다.")
    if not model:
        raise LLMError(".env에 LLM_MODEL(OpenAI 모델명)을 넣으세요.")
    from openai import OpenAI

    client = OpenAI(api_key=config.OPENAI_API_KEY)
    resp = client.chat.completions.create(
        model=model, temperature=config.LLM_TEMPERATURE,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}])
    tokens = resp.usage.total_tokens if resp.usage else None
    return resp.choices[0].message.content or "", tokens


def complete_json(task: str, system: str, prompt: str, schema: type[BaseModel], mode: str = "live",
                  mock_fn: Callable[[], dict] | None = None, max_attempts: int = 4) -> LLMResult:
    provider, model = provider_and_model()
    key = cache_key(provider, model, task, system, prompt, schema.__name__)
    hit = _cache_get(key)
    if hit is not None:
        return LLMResult(hit, True, provider, model, None, 0)
    if mode == "demo":
        raise CacheMiss(f"데모 캐시에 없음(task={task}). `python scripts/build_demo_cache.py`로 먼저 캐시를 만드세요.")

    if provider == "mock":
        if mock_fn is None:
            raise LLMError(f"mock 응답 함수가 없습니다(task={task}).")
        data = schema.model_validate(mock_fn()).model_dump()
        _cache_put(key, provider, model, task, prompt, data)
        return LLMResult(data, False, provider, model, 0, 1)

    call = {"gemini": _call_gemini, "openai": _call_openai}.get(provider)
    if call is None:
        raise LLMError(f"알 수 없는 LLM_PROVIDER: {provider}")

    cur_prompt, last_err, total_tokens = prompt, None, 0
    for attempt in range(1, max_attempts + 1):
        try:
            text, tokens = call(model, system, cur_prompt, schema)
            total_tokens += tokens or 0
            data = schema.model_validate(_extract_json(text)).model_dump()
            _cache_put(key, provider, model, task, prompt, data)
            return LLMResult(data, False, provider, model, total_tokens, attempt)
        except (ValidationError, json.JSONDecodeError) as e:
            last_err = e
            cur_prompt = prompt + f"\n\n[이전 응답 형식 오류]\n{str(e)[:800]}\n스키마에 맞는 JSON만 다시 출력하세요."
        except LLMError:
            raise
        except Exception as e:  # 429(무료 티어 분당 한도) 등
            last_err = e
            wait = min(60, 5 * 2 ** attempt)
            log.warning("LLM 호출 실패(%s), %ds 후 재시도: %s", task, wait, e)
            time.sleep(wait)
    raise LLMError(f"LLM 응답 실패(task={task}): {last_err}")


def schema_hint(schema: type[BaseModel]) -> str:
    """프롬프트에 붙일 JSON 스키마(키 순서 고정)."""
    return json.dumps(schema.model_json_schema(), ensure_ascii=False, sort_keys=True)
