"""환경 점검: .env 키, DB, 사건 수, 수출 규제 확인 상태, 데모 캐시 크기.

    python scripts/doctor.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

import config  # noqa: E402
from src import db  # noqa: E402
from src.llm.client import provider_and_model  # noqa: E402


def line(ok: bool, msg: str) -> None:
    print(("  [OK]  " if ok else "  [!!]  ") + msg)


def main() -> int:
    print(f"DATA_MODE={config.DATA_MODE}  DB={db.db_path()}")
    prov, model = provider_and_model()
    print("\n.env")
    line(prov in ("gemini", "openai", "mock"), f"LLM_PROVIDER={prov}, LLM_MODEL={model or '(기본값 없음)'}")
    if prov == "gemini":
        line(bool(config.GEMINI_API_KEY), "GEMINI_API_KEY")
    if prov == "openai":
        line(bool(config.OPENAI_API_KEY), "OPENAI_API_KEY")
    if prov == "mock":
        line(False, "mock LLM은 개발용입니다. 시연 전 gemini/openai로 바꾸세요.")
    line(bool(config.ALPHAVANTAGE_API_KEY), "ALPHAVANTAGE_API_KEY (실적 EPS 서프라이즈·뉴스)")
    line(bool(config.SEC_USER_AGENT), "SEC_USER_AGENT (EDGAR 필수 헤더)")

    print("\n데이터")
    line(config.PRICES_CSV.exists(), f"가격 파일 {config.PRICES_CSV.name}")
    if not db.db_exists():
        line(False, "DB 없음 → python scripts/build_all.py")
        return 1
    ev = db.read_df("SELECT event_type, COUNT(*) n FROM events GROUP BY event_type")
    for _, r in ev.iterrows():
        line(r["n"] > 0, f"사건 {r['event_type']}: {r['n']}건")
    line(db.get_meta("data_mode") == config.DATA_MODE, f"DB 데이터 모드: {db.get_meta('data_mode')}")
    print(f"        가격 마지막 날짜: {db.get_meta('price_last_date')} / 구축: {db.get_meta('built_at')}")

    xc = pd.read_csv(config.EXPORT_CONTROLS_CSV, dtype=str).fillna("")
    unv = xc[~xc["verified"].str.upper().isin(["TRUE", "1"])]
    line(len(unv) == 0, f"수출 규제 미확인 행 {len(unv)}개 (확인 후 verified=TRUE): "
                        + ", ".join(unv["announced_date"].tolist()))
    unk = xc[(xc["session"] == "unknown") & xc["verified"].str.upper().isin(["TRUE", "1"])]
    print(f"        발표 시각 미상(session=unknown) 행 {len(unk)}개 — 특히 2026-11-16은 시각 확인 필요")

    print("\n데모 캐시")
    c = db.read_df("SELECT provider, model, task, COUNT(*) n FROM llm_cache GROUP BY provider, model, task")
    if c.empty:
        line(False, "캐시 없음 → python scripts/build_demo_cache.py")
    for _, r in c.iterrows():
        cur = (r["provider"], r["model"]) == (prov, model)
        line(cur, f"{r['provider']}/{r['model']} {r['task']}: {r['n']}개" + ("" if cur else " (현재 설정과 다른 모델 → 데모에서 안 쓰임)"))
    line(config.BACKTEST_CSV.exists(), f"백테스트 결과 {config.BACKTEST_CSV.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
