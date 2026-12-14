"""데모 캐시 생성 + 오프라인 재생 확인(피드백 반영).

1) data/scenarios.json 의 시나리오를 라이브 모드로 한 번씩 실행 → LLM 응답이 llm_cache에 저장된다.
2) 바로 이어서 같은 시나리오를 데모 모드(캐시만, 네트워크 0회)로 다시 실행해 캐시 적중을 확인한다.
   하나라도 CacheMiss가 나면 실패로 표시한다 → 프롬프트에 가변 값이 섞였다는 뜻.

사용법
    python scripts/build_demo_cache.py               # 전체 시나리오
    python scripts/build_demo_cache.py --only nvda_remote_access msft_remote_access
    python scripts/build_demo_cache.py --verify-only # 2)만
시연 전날: 이 스크립트 실행 → 와이파이를 끄고 streamlit run app.py 로 데모 모드 확인.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import scenarios as SC  # noqa: E402
from src.agents import graph as G  # noqa: E402
from src.analysis.datastore import get_store  # noqa: E402
from src.llm.client import provider_and_model  # noqa: E402


def run_one(s: dict, mode: str) -> dict:
    inp = SC.to_inputs(s, get_store())
    st = G.initial_state(inp["news"], inp["ticker"], mode=mode, scenario=s["id"],
                         t0_hint=inp.get("t0_hint"), inject_error=inp.get("inject_error", False))
    return G.run(st)


def summarize(out: dict) -> str:
    nodes = [t["node"].replace("_agent", "") + ("!" if t.get("status") == "retry" else "") for t in out.get("trace", [])]
    return f"{out.get('status')} | {' → '.join(nodes)}" + (f" | {out.get('error')}" if out.get("error") else "")


def verified(out: dict) -> bool:
    return bool(out.get("status") == "ok" and out.get("report") and not out.get("unresolved")
                and out.get("critique", {}).get("verdict") == "pass"
                and not any(t.get("llm", {}).get("error") for t in out["trace"]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--verify-only", action="store_true")
    args = ap.parse_args()
    prov, model = provider_and_model()
    print(f"LLM: {prov} / {model}")
    scs = [s for s in SC.load() if not args.only or s["id"] in args.only]
    ok = bool(scs)
    if not args.verify_only:
        print("\n[1] 라이브 실행으로 캐시 채우기")
        for s in scs:
            t = time.time()
            out = run_one(s, "live")
            print(f"  {s['id']:<28} {summarize(out)} ({time.time() - t:.1f}s)")
            ok &= verified(out)
    print("\n[2] 데모 모드 재생 확인(캐시만 사용)")
    for s in scs:
        out = run_one(s, "demo")
        hit = verified(out) and all(t.get("llm", {}).get("cached", True) for t in out["trace"])
        ok &= hit
        print(f"  {'OK ' if hit else 'MISS'} {s['id']:<28} {summarize(out)}")
    print("\n결과:", "모든 시나리오가 캐시만으로 재생됩니다." if ok else "실패한 시나리오가 있습니다(위 로그 확인).")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
