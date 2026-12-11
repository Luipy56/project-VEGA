#!/usr/bin/env bash
set -euo pipefail
# Best-effort: comment on issues referenced as Refs #N / Fixes #N in the commit message.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
sha="${1:-HEAD}"
sha=$(git rev-parse "$sha")
msg=$(git log -1 --format=%B "$sha")
nums=$(echo "$msg" | grep -oE "(Refs|Fixes|Closes) #[0-9]+" | grep -oE "[0-9]+" | sort -u || true)
[[ -n "$nums" ]] || exit 0
command -v gh >/dev/null 2>&1 || { echo "gh not available; skip issue comments"; exit 0; }
url=$(gh browse -n 2>/dev/null || true)
for n in $nums; do
  gh issue comment "$n" --body "Linked commit: \`$sha\`"$n"$(git log -1 --oneline "$sha")" 2>/dev/null || true
done
