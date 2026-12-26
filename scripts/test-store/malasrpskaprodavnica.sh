#!/usr/bin/env bash
# Покрени скенирање за malasrpskaprodavnica.rs
set -uo pipefail
cd "$(dirname "$0")/../.."

if [ -z "${DISPLAY:-}" ]; then
  if ! pgrep -x Xvfb >/dev/null 2>&1; then
    Xvfb :99 -screen 0 1600x1200x24 >/dev/null 2>&1 &
    sleep 2
  fi
  export DISPLAY=:99
fi

PY=".venv/bin/python"
[ -x "$PY" ] || PY="python3"
PYTHONPATH=src "$PY" src/automation/malasrpskaprodavnica.py "$@"
