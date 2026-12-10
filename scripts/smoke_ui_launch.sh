#!/usr/bin/env bash
# Launch VEGA UI briefly; fail if Cocoa aborts (CGSConnectionByID / Abort trap).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
# shellcheck disable=SC1091
source .venv/bin/activate

LOG="$(mktemp -t vega-smoke)"
PID=""
cleanup() {
  if [[ -n "${PID}" ]] && kill -0 "$PID" 2>/dev/null; then
    kill "$PID" 2>/dev/null || true
    wait "$PID" 2>/dev/null || true
  fi
  rm -f "$LOG"
}
trap cleanup EXIT

python scripts/smoke_ui_launch.py >"$LOG" 2>&1 &
PID=$!

for _ in $(seq 1 50); do
  if ! kill -0 "$PID" 2>/dev/null; then
    set +e
    wait "$PID"
    EC=$?
    set -e
    if grep -E "CGSConnectionByID|Abort trap|Assertion failed" "$LOG" >/dev/null; then
      echo "SMOKE FAIL: Cocoa/AppKit abort" >&2
      sed -n '1,100p' "$LOG" >&2
      exit 1
    fi
    echo "SMOKE OK: UI launched without Cocoa abort (exit=$EC)"
    exit 0
  fi
  sleep 0.4
done

echo "SMOKE FAIL: UI still running after timeout" >&2
sed -n '1,100p' "$LOG" >&2
exit 1
