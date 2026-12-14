#!/bin/bash
set -eu
cd "$(dirname "$0")"
export PYTHONUTF8=1
if [[ ! -x .venv/bin/python ]]; then
  if command -v python3.12 >/dev/null; then
    python3.12 -m venv .venv
  else
    python3 -m venv .venv
  fi
fi
.venv/bin/python scripts/start_demo.py "$@"
