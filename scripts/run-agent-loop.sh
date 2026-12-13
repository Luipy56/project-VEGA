#!/usr/bin/env bash
# Detached-friendly launcher for Project VEGA agent-loop (macOS Aqua / LaunchAgent).
# Puts ~/.local/bin on PATH so cursor-agent is visible (SSH/LaunchAgent lack login PATH).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="${HOME}/.local/bin:/opt/homebrew/bin:${PATH}"
cd "$ROOT"

mkdir -p "${ROOT}/.runtime" "${ROOT}/agents/state/locks" artifacts/logs
LOG="artifacts/logs/agent-loop-$(date -u +%Y%m%d-%H%M%S).log"
ln -sfn "$(basename "$LOG")" artifacts/logs/agent-loop-latest.log

if [[ "${VEGA_AGENT_LOOP_DAEMONIZED:-}" == "1" ]]; then
  echo "starting agent-loop → $LOG"
  exec ./agents/agent-loop.sh >>"$LOG" 2>&1
fi

echo "starting agent-loop (daemonized) → $LOG"

if command -v setsid >/dev/null 2>&1; then
  VEGA_AGENT_LOOP_DAEMONIZED=1 setsid -f "$ROOT/scripts/run-agent-loop.sh" </dev/null
  exit 0
fi

python3 - "$ROOT" <<'PY'
import os, sys
root = sys.argv[1]
script = os.path.join(root, "scripts", "run-agent-loop.sh")
if os.fork() > 0:
    sys.exit(0)
os.setsid()
if os.fork() > 0:
    sys.exit(0)
os.chdir(root)
os.environ["VEGA_AGENT_LOOP_DAEMONIZED"] = "1"
os.environ["PATH"] = (
    os.path.expanduser("~/.local/bin")
    + os.pathsep
    + "/opt/homebrew/bin"
    + os.pathsep
    + os.environ.get("PATH", "")
)
devnull = os.open(os.devnull, os.O_RDWR)
os.dup2(devnull, 0)
os.execv("/bin/bash", ["bash", script])
PY
