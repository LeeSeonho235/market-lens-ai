"""외부 API 호출 공통부: 원본 응답을 data/raw/에 저장해 같은 요청을 다시 보내지 않는다."""
from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path

import requests

import config

log = logging.getLogger(__name__)


class FetchError(RuntimeError):
    pass


def raw_path(name: str) -> Path:
    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    return config.RAW_DIR / name


def get(url: str, *, params: dict | None = None, headers: dict | None = None,
        timeout: int = 30, retries: int = 3, backoff: float = 2.0) -> requests.Response:
    last = None
    for i in range(retries):
        try:
            r = requests.get(url, params=params, headers=headers, timeout=timeout)
            if r.status_code == 429:
                wait = backoff * (2 ** i)
                if i + 1 < retries:
                    log.warning("429 Too Many Requests (%.0fs 대기)", wait)
                    time.sleep(wait)
                last = "429"
                continue
            r.raise_for_status()
            return r
        except requests.RequestException as e:  # 네트워크 오류
            last = type(e).__name__
            if i + 1 < retries:
                time.sleep(backoff * (2 ** i))
    raise FetchError(f"요청 실패 ({last})")


def cached_json(name: str, fetch, refresh: bool = False):
    """name 파일이 있으면 읽고, 없거나 refresh면 fetch()로 받아 저장한다."""
    p = raw_path(name)
    if p.exists() and not refresh:
        return json.loads(p.read_text(encoding="utf-8"))
    data = fetch()
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data


def cached_text(name: str, fetch, refresh: bool = False) -> str:
    p = raw_path(name)
    if p.exists() and not refresh:
        return p.read_text(encoding="utf-8")
    text = fetch()
    p.write_text(text, encoding="utf-8")
    return text


def short_hash(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:12]
