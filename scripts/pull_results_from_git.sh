#!/usr/bin/env bash
# Pull scan results (scorecard.json files) from the results branch into out/.
#
# The results branch holds exactly one commit containing only
# <store>/scorecard.json files, so extraction lands them directly in out/.
#
# Usage: ./scripts/pull_results_from_git.sh [remote]   (default: origin)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

REMOTE="${1:-origin}"
BRANCH="results"

if ! git remote get-url "$REMOTE" >/dev/null 2>&1; then
  echo "ERROR: git remote '$REMOTE' not found." >&2
  echo "Results can only be pulled from a git clone; otherwise run the scans." >&2
  exit 1
fi

git fetch "$REMOTE" "$BRANCH"

if ! git rev-parse --verify --quiet FETCH_HEAD >/dev/null 2>&1; then
  echo "ERROR: branch '$BRANCH' not found on $REMOTE." >&2
  echo "Publish it first with ./scripts/publish_results.sh" >&2
  exit 1
fi

mkdir -p out
git archive FETCH_HEAD | tar -x -C out

n="$(find out -mindepth 2 -maxdepth 2 -name scorecard.json | wc -l)"
echo "Pulled $n scorecard.json files from $REMOTE/$BRANCH into out/"
