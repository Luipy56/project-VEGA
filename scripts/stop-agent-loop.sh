#!/usr/bin/env bash
# Stop Project VEGA agent-loop processes belonging to this repo only.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
echo "stop-agent-loop: repo=$ROOT"

stopped=0
for pid in $(pgrep -f "agent-loop.sh" 2>/dev/null || true); do
  cmd="$(ps -p "$pid" -o command= 2>/dev/null || true)"
  cwd="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1)"
  case "$cwd" in
    "$ROOT"|"$ROOT"/*) ;;
    *)
      [[ "$cmd" == *"$ROOT"* ]] || continue
      ;;
  esac
  case "$cmd" in
    *agent-loop.sh*) ;;
    *) continue ;;
  esac
  echo "stop-agent-loop: stopping pid=$pid"
  pkill -P "$pid" 2>/dev/null || true
  kill "$pid" 2>/dev/null || true
  stopped=1
done
rm -f "$ROOT/agents/state/locks/agent-loop.lock" "$ROOT/agents/state/locks/agent-loop.pid" 2>/dev/null || true
if [[ "$stopped" -eq 1 ]]; then
  echo "stop-agent-loop: stopped (repo=$ROOT)"
else
  echo "stop-agent-loop: no running loop"
fi
