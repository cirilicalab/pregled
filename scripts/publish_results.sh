#!/usr/bin/env bash
# Publish scan results (out/*/scorecard.json) to the results branch as a
# single fresh commit (no history growth).
#
# Uses an isolated temporary index and work tree: your current checkout and
# main branch are never modified. Force-pushes refs/heads/results to origin.
#
# Usage: ./scripts/publish_results.sh [remote]   (default remote: origin)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

REMOTE="${1:-origin}"
BRANCH="results"

git config user.name >/dev/null 2>&1 || {
  echo "ERROR: git user.name is not configured." >&2
  exit 1
}
git config user.email >/dev/null 2>&1 || {
  echo "ERROR: git user.email is not configured." >&2
  exit 1
}

mapfile -t scorecards < <(find out -mindepth 2 -maxdepth 2 \
  -name scorecard.json | sort)
if [ "${#scorecards[@]}" -eq 0 ]; then
  echo "ERROR: no out/*/scorecard.json found; run the scans first." >&2
  exit 1
fi

tmp_index="$(mktemp)"
tmp_tree="$(mktemp -d)"
trap 'rm -f "$tmp_index"; rm -rf "$tmp_tree"' EXIT
rm -f "$tmp_index"

for f in "${scorecards[@]}"; do
  store_dir="$(dirname "$f")"          # out/<store>
  store="${store_dir#out/}"            # <store> (branch holds <store>/scorecard.json)
  mkdir -p "$tmp_tree/$store"
  cp "$f" "$tmp_tree/$store/scorecard.json"
done

GIT_INDEX_FILE="$tmp_index" git --work-tree="$tmp_tree" add -f -A
tree="$(GIT_INDEX_FILE="$tmp_index" git write-tree)"
commit="$(git commit-tree "$tree" -m "Scan results ($(date -u +%Y-%m-%dT%H:%M:%SZ))")"
git update-ref "refs/heads/$BRANCH" "$commit"

git push --force "$REMOTE" "refs/heads/$BRANCH:refs/heads/$BRANCH"
echo "Published ${#scorecards[@]} scorecard.json files to $REMOTE/$BRANCH (commit $commit)"
