#!/usr/bin/env bash
# Launch VEGA Core Experimental — Minimal JSON Core + native Ollama /api/chat.
# Never falls back to pydantic_ai. Production VEGA.app is not used.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

export VEGA_LAUNCHER_NAME="VEGA Core Experimental"
export VEGA_AGENT_BACKEND=vega_core
export VEGA_TTS_REF_B_STRICT="${VEGA_TTS_REF_B_STRICT:-1}"
export VEGA_CORE_DIAG="${VEGA_CORE_DIAG:-1}"
export VEGA_TTS=1
export VEGA_TTS_QWEN3=1
export VEGA_TTS_RVC=0
export VEGA_VEMA_MOCK="${VEGA_VEMA_MOCK:-1}"
export VEGA_LOG_TRANSCRIPTS="${VEGA_LOG_TRANSCRIPTS:-1}"

if [[ ! -f "$ROOT/experiments/phase2b/vega_core/core.py" ]]; then
  echo "ERROR: experimental Core missing at experiments/phase2b/vega_core/" >&2
  osascript -e 'display alert "VEGA Core Experimental" message "Experimental Core package missing. Refusing to start (no legacy fallback)."' || true
  exit 1
fi
if [[ "$(basename "$ROOT")" != "project-VEGA-v1-phase1-memory" ]]; then
  echo "ERROR: refuse launch outside phase1 worktree (got $ROOT)" >&2
  exit 1
fi
if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
  echo "ERROR: missing .venv" >&2
  exit 1
fi
if [[ ! -f "$ROOT/config.local.toml" ]]; then
  echo "ERROR: missing config.local.toml" >&2
  exit 1
fi

STAMP="$(date +%Y%m%d-%H%M%S)"
export VEGA_RUN_ID="core-exp-${STAMP}"
LOG_ROOT="$ROOT/logs/vega-core-experimental/runs/${VEGA_RUN_ID}"
mkdir -p "$LOG_ROOT"
export VEGA_LOG_DIR="$LOG_ROOT"
echo "VEGA_CORE_DIAG=$VEGA_CORE_DIAG"
echo "Diagnostics stay local under $LOG_ROOT"

PREFLIGHT_LOG="$LOG_ROOT/preflight-${STAMP}.txt"

{
  echo "ROOT=$ROOT"
  echo "VEGA_RUN_ID=$VEGA_RUN_ID"
  echo "VEGA_LAUNCHER_NAME=$VEGA_LAUNCHER_NAME"
  echo "VEGA_AGENT_BACKEND=$VEGA_AGENT_BACKEND"
  echo "branch=$(git -C "$ROOT" branch --show-current 2>/dev/null || true)"
  echo "commit=$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || true)"
  echo "version=$("$ROOT/.venv/bin/python" -c 'from version import __version__; print(__version__)')"
  echo "ref_b_wav=$HOME/Library/Caches/vega-voice-lab/refs/excerpt_01b_v1.wav"
  ls -la "$HOME/Library/Caches/vega-voice-lab/refs/excerpt_01b_v1.wav" "$HOME/Library/Caches/vega-voice-lab/refs/excerpt_01b_v1.txt" 2>&1 || true
  echo "--- ollama ---"
  curl -fsS --max-time 2 http://127.0.0.1:11434/api/tags >/dev/null && echo "ollama_ok" || echo "ollama_DOWN"
} | tee "$PREFLIGHT_LOG"

# Fail closed: Core must import; backend must resolve to vega_core; no pydantic path.
"$ROOT/.venv/bin/python" - <<'PY'
import os
import sys
from pathlib import Path

root = Path(".").resolve()
sys.path.insert(0, str(root))
os.environ["VEGA_AGENT_BACKEND"] = "vega_core"

from context.agent_local_client import agent_backend_name
from context.vega_core_backend import core_import_ok, startup_verification

assert agent_backend_name({}) == "vega_core", agent_backend_name({})
ok, detail = core_import_ok()
assert ok, detail
startup_verification()
print("CORE_EXPERIMENTAL_GATES_OK")
PY

echo "Starting GUI via ./run.sh (harness=vega_core) …"
exec ./run.sh "$@"
