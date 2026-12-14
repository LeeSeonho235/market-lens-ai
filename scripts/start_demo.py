"""최초 설치만 네트워크를 사용한다. 설치가 끝난 환경에서는 즉시 재생한다."""

import os
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def ready():
    for line in (
        (ROOT / "requirements-lock.txt").read_text(encoding="utf8").splitlines()
    ):
        if not line or line.startswith("#"):
            continue
        name, expected = line.split("==")
        try:
            if version(name) != expected:
                return False
        except PackageNotFoundError:
            return False
    return True


def main():
    if not (3, 12) <= sys.version_info[:2] <= (3, 13):
        raise SystemExit("Python 3.12 또는 3.13을 설치하세요.")
    if not ready():
        if sys.prefix == sys.base_prefix:
            raise SystemExit("프로젝트 가상환경에서 실행하세요.")
        print("고정 의존성 설치 중 · 인터넷 연결이 필요합니다.", flush=True)
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-r", "requirements-lock.txt"],
            cwd=ROOT,
            check=True,
        )
    os.chdir(ROOT)
    os.execv(sys.executable, [sys.executable, "scripts/offline_demo.py", *sys.argv[1:]])


if __name__ == "__main__":
    main()
