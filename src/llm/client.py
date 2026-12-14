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
from src.llm import usage as meter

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


def _status(exc):
    for value in (getattr(exc, "status_code", None), getattr(exc, "code", None),
                  getattr(getattr(exc, "response", None), "status_code", None)):
        if str(value).isdigit():
            return int(value)
    return None


def _call_gemini(model: str, system: str, prompt: str, schema: type[BaseModel], *, structured=True) -> tuple[str, int | None]:
    if not config.GEMINI_API_KEY:
        raise LLMError(".env에 GEMINI_API_KEY가 없습니다.")
    from google import genai
    from google.genai import types

    options = types.HttpOptions(timeout=int(config.LLM_TIMEOUT_SECONDS * 1000),
                                retry_options=types.HttpRetryOptions(attempts=1))
    cfg = dict(system_instruction=system, temperature=config.LLM_TEMPERATURE,
               response_mime_type="application/json")
    if structured:
        cfg["response_json_schema"] = schema.model_json_schema()
    with genai.Client(api_key=config.GEMINI_API_KEY, http_options=options) as client:
        meter.generation("gemini", model, "calls")
        resp = client.models.generate_content(model=model, contents=prompt,
                                              config=types.GenerateContentConfig(**cfg))
    usage = getattr(resp, "usage_metadata", None)
    tokens = getattr(usage, "total_token_count", None) if usage else None
    meter.received(tokens, getattr(usage, "prompt_token_count", None))
    return resp.text or "", tokens


def _call_openai(model: str, system: str, prompt: str, schema: type[BaseModel]) -> tuple[str, int | None]:
    if not config.OPENAI_API_KEY:
        raise LLMError(".env에 OPENAI_API_KEY가 없습니다.")
    if not model:
        raise LLMError(".env에 LLM_MODEL(OpenAI 모델명)을 넣으세요.")
    from openai import OpenAI

    with OpenAI(api_key=config.OPENAI_API_KEY, timeout=config.LLM_TIMEOUT_SECONDS, max_retries=0) as client:
        meter.generation("openai", model, "calls")
        resp = client.chat.completions.create(
            model=model, temperature=config.LLM_TEMPERATURE,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}])
    tokens = resp.usage.total_tokens if resp.usage else None
    meter.received(tokens, getattr(resp.usage, "prompt_tokens", None))
    return resp.choices[0].message.content or "", tokens


def complete_json(task: str, system: str, prompt: str, schema: type[BaseModel], mode: str = "live",
                  mock_fn: Callable[[], dict] | None = None, max_attempts: int = 2) -> LLMResult:
    provider, model = provider_and_model()
    key = cache_key(provider, model, task, system, prompt, schema.__name__)
    meter.tool("SQLite · 응답 캐시")
    hit = _cache_get(key)
    if hit is not None:
        meter.generation(provider,model,"cache_hits")
        log.info("LLM task=%s model=%s cache=hit", task, model)
        return LLMResult(hit, True, provider, model, None, 0)
    if mode == "demo":
        raise CacheMiss(f"데모 캐시에 없음(task={task}). `python scripts/build_demo_cache.py`로 먼저 캐시를 만드세요.")

    if provider == "mock":
        if mock_fn is None:
            raise LLMError(f"mock 응답 함수가 없습니다(task={task}).")
        meter.generation(provider,model,"mock")
        data = schema.model_validate(mock_fn()).model_dump()
        _cache_put(key, provider, model, task, prompt, data)
        return LLMResult(data, False, provider, model, 0, 1)

    if re.search(r"(?i)(?:[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?:sk-|ghp_|AIza)[\w-]{16,}|(?:api[_-]?key|password|access_token|authorization)\s*[:=]\s*\S+|010[- ]?\d{4}[- ]?\d{4})", prompt):
        raise LLMError("개인 연락처 또는 인증정보로 보이는 값이 있어 모델 전송을 중단했습니다.")
    call = {"gemini": _call_gemini, "openai": _call_openai}.get(provider)
    if call is None:
        raise LLMError(f"알 수 없는 LLM_PROVIDER: {provider}")

    # Schema fallback and transient retries share one request budget.
    cur_prompt, total_tokens, structured = prompt, 0, True
    limit = min(2, max(1, max_attempts))
    for attempt in range(1, limit + 1):
        start = time.monotonic()
        log.info("LLM start task=%s model=%s attempt=%d/%d", task, model, attempt, limit)
        try:
            kwargs = {"structured": structured} if provider == "gemini" else {}
            text, tokens = call(model, system, cur_prompt, schema, **kwargs)
        except LLMError:
            raise
        except Exception as exc:
            code = _status(exc)
            meter.tool("호출 실패 · "+str(code or type(exc).__name__))
            name = type(exc).__name__
            log.warning("LLM task=%s model=%s attempt=%d/%d status=%s type=%s elapsed=%.2fs",
                        task, model, attempt, limit, code, name, time.monotonic()-start)
            if attempt < limit:
                if (provider == "gemini" and structured and code == 400
                        and "schema" in str(exc).lower()):
                    structured = False
                    continue
                if code in (500, 502, 503, 504):
                    time.sleep(1)
                    continue
            reason = {
                429: "호출 한도 초과. 할당량을 확인하거나 잠시 후 다시 시도하세요.",
                401: "API 키를 확인하세요.", 403: "모델 접근 권한을 확인하세요.",
                404: "모델 이름을 확인하세요.",
            }.get(code, "모델 호출 실패. 네트워크와 서비스 상태를 확인하세요.")
            if isinstance(exc, TimeoutError) or "timeout" in name.lower():
                reason = f"응답 시간 초과. 요청 제한 {config.LLM_TIMEOUT_SECONDS:g}초."
            raise LLMError(f"{task} · {model} · {code or name} · {reason}") from None

        total_tokens += tokens or 0
        try:
            data = schema.model_validate(_extract_json(text)).model_dump()
        except (ValidationError, json.JSONDecodeError) as exc:
            log.warning("LLM task=%s model=%s attempt=%d/%d status=invalid_json type=%s elapsed=%.2fs",
                        task, model, attempt, limit, type(exc).__name__, time.monotonic() - start)
            if attempt == limit:
                raise LLMError(f"{task} · {model} · JSON 형식 검증 실패 ({attempt}회)") from None
            cur_prompt = prompt + "\n\n[이전 응답 형식 오류] 필수 필드와 타입을 확인하고 스키마에 맞는 JSON만 출력하세요."
            continue
        log.info("LLM task=%s model=%s attempt=%d/%d status=ok elapsed=%.2fs",
                 task, model, attempt, limit, time.monotonic() - start)
        # A local write error must not trigger another paid generation.
        try:
            _cache_put(key, provider, model, task, prompt, data)
        except Exception as exc:
            log.warning("LLM task=%s model=%s attempt=%d/%d status=cache_write type=%s elapsed=%.2fs",
                        task, model, attempt, limit, type(exc).__name__, time.monotonic() - start)
            raise
        return LLMResult(data, False, provider, model, total_tokens, attempt)


def schema_hint(schema: type[BaseModel]) -> str:
    """프롬프트에 붙일 JSON 스키마(키 순서 고정)."""
    return json.dumps(schema.model_json_schema(), ensure_ascii=False, sort_keys=True)
