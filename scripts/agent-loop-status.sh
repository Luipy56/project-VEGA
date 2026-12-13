#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
count=0
pids=()
for pid in $(pgrep -f "agent-loop.sh" 2>/dev/null || true); do
  cwd="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1)"
  cmd="$(ps -p "$pid" -o command= 2>/dev/null || true)"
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
  pids+=("$pid")
  count=$((count + 1))
done
echo "agent-loop-status: repo=project-VEGA top_level_count=${count} pids=${pids[*]:-none}"
if [[ "$count" -gt 0 ]]; then
  ps -p "${pids[@]}" -o pid,etime,command 2>/dev/null || true
  exit 0
fi
exit 1
