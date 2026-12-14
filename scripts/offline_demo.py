"""원본 DB를 수정하지 않고 6개 시나리오를 모의 실행한 뒤 캐시 전용 앱을 연다."""

import argparse
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="재생 확인 후 종료")
    parser.add_argument("--port", type=int, default=8501)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="market-lens-") as tmp:
        target = Path(tmp) / "demo.db"
        source = (ROOT / "data" / "market_lens.db").as_uri() + "?mode=ro"
        with sqlite3.connect(source, uri=True) as original, sqlite3.connect(target) as copy:
            original.backup(copy)
        original.close()
        copy.close()
        env = dict(
            os.environ,
            DATA_MODE="real",
            LLM_PROVIDER="mock",
            LLM_MODEL="mock-v1",
            MARKET_LENS_OFFLINE_DB=str(target),
            STREAMLIT_BROWSER_GATHER_USAGE_STATS="false",
        )
        print("오프라인 모의 시연 · 제공된 시장 데이터와 가상 LLM 응답을 사용합니다.", flush=True)
        subprocess.run([sys.executable, "scripts/build_demo_cache.py"], env=env, cwd=ROOT, check=True)
        if not args.check:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "streamlit",
                    "run",
                    "app.py",
                    "--server.port",
                    str(args.port),
                    "--server.address",
                    "127.0.0.1",
                ],
                env=env,
                cwd=ROOT,
                check=True,
            )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("오프라인 시연을 종료했습니다.")
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode) from None
