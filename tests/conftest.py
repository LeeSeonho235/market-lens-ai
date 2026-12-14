"""테스트 공용: 임시 폴더에 합성 데이터 DB를 만들고 mock LLM으로 설정한다(네트워크 불필요)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from src import db  # noqa: E402
from src.analysis import datastore  # noqa: E402


@pytest.fixture(scope="session")
def synthetic_store(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("ml")
    mp = pytest.MonkeyPatch()
    mp.setattr(config, "IS_SYNTHETIC", True)
    mp.setattr(config, "DATA_MODE", "synthetic")
    mp.setattr(config, "PRICES_CSV", tmp / "prices.csv")
    mp.setattr(config, "BACKTEST_CSV", tmp / "bt.csv")
    mp.setattr(config, "RAW_DIR", tmp / "raw")
    mp.setattr(config, "LLM_PROVIDER", "mock")
    mp.setattr(config, "LLM_MODEL", "mock-v1")
    db.set_db_path(tmp / "test.db")
    datastore.reset_store()
    spec = importlib.util.spec_from_file_location("build_all", ROOT / "scripts" / "build_all.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    old_argv = sys.argv
    sys.argv = ["build_all.py"]
    try:
        assert mod.main() == 0
    finally:
        sys.argv = old_argv
    yield datastore.get_store()
    datastore.reset_store()
    db.set_db_path(None)
    mp.undo()
