#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
branch="${AGENT_INTEGRATION_BRANCH:-main}"
current="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo "")"
if [[ -n "$current" && "$current" != "$branch" ]]; then
  git checkout "$branch" 2>/dev/null || git checkout -b "$branch"
fi
if git remote get-url origin >/dev/null 2>&1; then
  git fetch origin "$branch" 2>/dev/null || true
  git pull --ff-only origin "$branch" 2>/dev/null || true
fi
exit 0
