#!/usr/bin/env bash
# Install all dependencies for Project Pregled on a fresh VM
# (Debian / Ubuntu / Linux Mint).
#
# Installs:
#   - System packages: Python 3 (+ venv/pip), Xvfb, procps, dnsutils,
#     DejaVu fonts (required by src/pregled.py), curl
#   - Google Chrome (system-wide, required by src/gigatron.py CHANNEL="chrome")
#   - Python virtualenv in .venv/ with packages from requirements.txt
#   - Playwright Chromium + system libraries + FFmpeg
#
# Safe to re-run. Usage: ./scripts/install.sh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

log() {
  printf '\n==> %s\n' "$*"
}

as_root() {
  if [ "$(id -u)" -eq 0 ]; then
    "$@"
  else
    sudo "$@"
  fi
}

if ! command -v apt-get >/dev/null 2>&1; then
  echo "ERROR: this installer supports Debian/Ubuntu/Mint (apt-get) only." >&2
  exit 1
fi
if [ "$(id -u)" -ne 0 ] && ! command -v sudo >/dev/null 2>&1; then
  echo "ERROR: run as root or install sudo first." >&2
  exit 1
fi

# 1. System packages --------------------------------------------------------
log "Installing system packages (Python, Xvfb, fonts, tools)"
as_root apt-get update
as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  python3 python3-venv python3-pip \
  xvfb procps dnsutils fonts-dejavu-core \
  git-crypt curl ca-certificates

# 2. Python virtual environment ---------------------------------------------
# Recreate .venv if missing, incomplete, or broken (e.g. copied from
# another machine whose interpreter path does not exist here).
if [ -e .venv ] && { [ ! -x .venv/bin/python ] || \
    ! .venv/bin/python -m pip --version >/dev/null 2>&1; }; then
  log "Removing unusable .venv"
  # vboxsf can briefly report ENOTEMPTY right after a Python process exits.
  rm -rf .venv 2>/dev/null || { sleep 1; rm -rf .venv; }
fi
if [ ! -x .venv/bin/python ]; then
  log "Creating virtual environment in .venv"
  # Start from a clean directory in case a previous venv creation failed halfway.
  rm -rf .venv 2>/dev/null || { sleep 1; rm -rf .venv; }
  # Pre-creating lib64 and using --copies avoids symlinks, which VirtualBox
  # shared folders (vboxsf) do not allow Linux guests to create.
  mkdir -p .venv/lib64
  python3 -m venv --copies .venv
fi

# Use the venv's bundled pip as-is: self-upgrading pip renames its own
# package directory, which fails on VirtualBox shared folders (vboxsf).
log "Installing Python packages from requirements.txt"
.venv/bin/python -m pip install -r requirements.txt

# 3. Playwright OS dependencies ---------------------------------------------
log "Installing Playwright system libraries"
as_root .venv/bin/playwright install-deps chromium

# 4. Google Chrome ------------------------------------------------------------
# Playwright's own `install chrome` rejects Linux Mint (ID=linuxmint), so
# install Google's official .deb directly; it also adds Google's apt repo
# so Chrome stays up to date (needed for Cloudflare Turnstile on gigatron.rs).
if [ ! -x /opt/google/chrome/chrome ]; then
  if [ "$(uname -m)" != "x86_64" ]; then
    echo "WARNING: Google Chrome is only available for x86_64; skipping." >&2
  else
    log "Installing Google Chrome stable"
    tmp_deb="$(mktemp --suffix=.deb)"
    trap 'rm -f "$tmp_deb"' EXIT
    curl -fsSL \
      https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb \
      -o "$tmp_deb"
    as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y "$tmp_deb"
    rm -f "$tmp_deb"
    trap - EXIT
  fi
fi

# 5. Playwright Chromium + FFmpeg ---------------------------------------------
log "Installing Playwright Chromium and FFmpeg"
.venv/bin/playwright install chromium

# 6. Local user config directory ----------------------------------------------
mkdir -p user

# 7. Verify -------------------------------------------------------------------
log "Verifying installation"
.venv/bin/python - <<'PY'
import shutil
from pathlib import Path

import fpdf
import PIL
import playwright_stealth
import yaml
from playwright.sync_api import sync_playwright

font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
assert font.is_file(), f"missing font: {font}"
for tool in ("Xvfb", "pgrep", "dig"):
    assert shutil.which(tool), f"missing tool: {tool}"

with sync_playwright() as p:
    browser = p.chromium.launch()
    print("  Playwright Chromium:", browser.version)
    browser.close()
    if Path("/opt/google/chrome/chrome").exists():
        chrome = p.chromium.launch(channel="chrome")
        print("  Google Chrome:", chrome.version)
        chrome.close()
print("  Fonts and system tools: OK")
PY

log "Setup complete"
if [ ! -f user/secrets/contact.json ]; then
  echo "Next: fill in customer data:"
  echo "  cp user/secrets-examples/contact.example.json user/secrets/contact.json"
  echo "  cp user/secrets-examples/email.example.json user/secrets/email.json   # only needed for bazzar.rs"
  echo
fi
cat <<EOF
Project Pregled is ready in $ROOT_DIR

  Full scan + static report:   ./run.sh
  Single store:                .venv/bin/python src/bigbang.py
  Rebuild HTML from out/:      .venv/bin/python src/build_www.py
EOF
