#!/usr/bin/env bash
# Publish www/ to the gh-pages branch as a single fresh commit (no history growth).
#
# Uses an isolated temporary index and work tree: your current checkout and
# main branch are never modified. Force-pushes refs/heads/gh-pages to origin.
#
# Usage: ./scripts/publish_pages.sh [remote]   (default remote: origin)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PY=".venv/bin/python"
[ -x "$PY" ] || PY="python3"

if [ ! -f www/index.html ]; then
  echo "www/index.html missing; building www/ from out/ first"
  "$PY" src/build_www.py
fi

REMOTE="${1:-origin}"
BRANCH="gh-pages"

git config user.name >/dev/null 2>&1 || {
  echo "ERROR: git user.name is not configured." >&2
  exit 1
}
git config user.email >/dev/null 2>&1 || {
  echo "ERROR: git user.email is not configured." >&2
  exit 1
}

tmp_index="$(mktemp)"
tmp_tree="$(mktemp -d)"
trap 'rm -f "$tmp_index"; rm -rf "$tmp_tree"' EXIT
rm -f "$tmp_index"

cp -r www/. "$tmp_tree/"
touch "$tmp_tree/.nojekyll"
echo "pregled.cirilicalab.org" > "$tmp_tree/CNAME"

GIT_INDEX_FILE="$tmp_index" git --work-tree="$tmp_tree" add -f -A
tree="$(GIT_INDEX_FILE="$tmp_index" git write-tree)"
commit="$(git commit-tree "$tree" -m "Publish www/ ($(date -u +%Y-%m-%dT%H:%M:%SZ))")"
git update-ref "refs/heads/$BRANCH" "$commit"

git push --force "$REMOTE" "refs/heads/$BRANCH:refs/heads/$BRANCH"
echo "Published $(find www -type f | wc -l) files from www/ to $REMOTE/$BRANCH (commit $commit)"

# keep the scan results (scorecard.json) on the results branch in sync too
"$ROOT_DIR/scripts/publish_results.sh" "$REMOTE"
