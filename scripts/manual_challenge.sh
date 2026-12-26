#!/usr/bin/env bash
# Ручно решавање Cloudflare провера за блокиране продавнице.
# Отвара Chrome прозоре један по један; сесија се чува у user/import/.
# Пример: ./scripts/manual_challenge.sh gigatron spcprodavnica
set -uo pipefail
cd "$(dirname "$0")/.."

if [ -z "${DISPLAY:-}" ]; then
  if ! pgrep -x Xvfb >/dev/null 2>&1; then
    Xvfb :99 -screen 0 1600x1200x24 >/dev/null 2>&1 &
    sleep 2
  fi
  export DISPLAY=:99
fi

PY=".venv/bin/python"
[ -x "$PY" ] || PY="python3"
PYTHONPATH=src "$PY" src/manual_challenge.py "$@"
