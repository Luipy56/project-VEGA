#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"

# Canonical launcher. VEGA Core is the default brain.
export VEGA_LAUNCHER_NAME="${VEGA_LAUNCHER_NAME:-VEGA}"
export VEGA_AGENT_BACKEND="${VEGA_AGENT_BACKEND:-vega_core}"
export VEGA_TTS_REF_B_STRICT="${VEGA_TTS_REF_B_STRICT:-1}"
# Development diagnostics stay off unless the operator sets VEGA_CORE_DIAG=1.
export VEGA_CORE_DIAG="${VEGA_CORE_DIAG:-0}"
export VEGA_LOG_TRANSCRIPTS="${VEGA_LOG_TRANSCRIPTS:-0}"

if [[ ! -d .venv ]]; then
  echo "Missing .venv - run ./install.sh first" >&2
  exit 1
fi
# shellcheck disable=SC1091
source .venv/bin/activate

if ! curl -fsS --max-time 2 http://127.0.0.1:11435/ >/dev/null 2>&1; then
  echo "Ollaya not reachable; starting ollaya serve..."
  nohup ollaya serve >"$ROOT/.ollaya-serve.log" 2>&1 &
  echo $! >"$ROOT/.ollaya-serve.pid"
  for _ in $(seq 1 40); do
    if curl -fsS --max-time 1 http://127.0.0.1:11435/ >/dev/null 2>&1; then
      break
    fi
    sleep 0.25
  done
fi

if ! curl -fsS --max-time 2 http://127.0.0.1:11435/api/tags >/dev/null 2>&1; then
  echo "Ollaya still unreachable at http://127.0.0.1:11435" >&2
  exit 1
fi

# Fail closed: Core must import. Do not fall back to legacy orchestration.
python - <<'PY'
from context.agent_local_client import agent_backend_name
from context.vega_core_backend import core_import_ok

backend = agent_backend_name({})
if backend != "vega_core" and __import__("os").environ.get("VEGA_AGENT_BACKEND", "vega_core") == "vega_core":
    raise SystemExit(f"expected vega_core backend, got {backend}")
if backend == "vega_core":
    ok, detail = core_import_ok()
    if not ok:
        raise SystemExit(f"VEGA Core unavailable: {detail}")
print(f"backend={backend}")
PY

# Do not pull here; install.sh owns model download.

# macOS Input Method Kit (Dictation / IME) often prints:
#   error messaging the mach port for IMKCFRunLoopWakeUpReliable
# That line comes from Apple frameworks, not VEGA. It is harmless and the
# app keeps working. Filter it from stderr unless VEGA_SHOW_OS_LOGS=1.
if [[ "${VEGA_SHOW_OS_LOGS:-0}" == "1" ]]; then
  exec python main.py "$@"
fi

python main.py "$@" 2> >(grep -v --line-buffered "IMKCFRunLoopWakeUpReliable" >&2 || true)
