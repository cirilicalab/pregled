#!/usr/bin/env bash
# Пројекат Преглед: покрени цео процес -
# скенирај продавнице једну по једну, па из json излаза и снимака екрана
# изгради статички сајт са резултатима у www/.
#
# Неке продавнице раде једино у правом (не headless) прегледачу, па је за
# њих потребан дисплеј; ако не постоји, подигни Xvfb.
set -uo pipefail
cd "$(dirname "$0")"

if [ -z "${DISPLAY:-}" ]; then
  if ! pgrep -x Xvfb >/dev/null 2>&1; then
    Xvfb :99 -screen 0 1600x1200x24 >/dev/null 2>&1 &
    sleep 2
  fi
  export DISPLAY=:99
fi

# Користи .venv из пројектног директоријума ако постоји, иначе системски Python.
PY=".venv/bin/python"
[ -x "$PY" ] || PY="python3"

scan_rc=0
"$PY" src/run.py || scan_rc=$?

# извештај се увек изграђује из оног што је скенирање произвело
"$PY" src/build_www.py

exit "$scan_rc"
