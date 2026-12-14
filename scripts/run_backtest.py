"""정량 코어 백테스트 실행 → data/backtest_results.csv (+ 예측 상세 CSV)."""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from src.analysis import backtest  # noqa: E402
from src.analysis.datastore import get_store  # noqa: E402


def main() -> int:
    t = time.time()
    store = get_store()
    pred = backtest.run(store)
    summ = backtest.summarize(pred)
    summ.to_csv(config.BACKTEST_CSV, index=False)
    pred.to_csv(config.BACKTEST_CSV.with_name(config.BACKTEST_CSV.stem + "_predictions.csv"), index=False)
    pd_opts = summ.copy()
    print(pd_opts.to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    print(f"\n저장: {config.BACKTEST_CSV}  ({time.time() - t:.1f}초)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
