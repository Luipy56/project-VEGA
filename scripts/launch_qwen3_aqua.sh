#!/usr/bin/env bash
# Launch VEGA Aqua from the Qwen3-TTS worktree only (0.0.105+).
# Do NOT use Desktop/Applications VEGA.app (those point at dirty main).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export VEGA_TTS="${VEGA_TTS:-1}"
export VEGA_TTS_QWEN3="${VEGA_TTS_QWEN3:-1}"
export VEGA_TTS_RVC="${VEGA_TTS_RVC:-0}"
if [[ ! -x .venv/bin/python ]]; then
  echo "Missing .venv — symlink to integrate venv or run ./install.sh" >&2
  exit 1
fi
echo "LAUNCH_ROOT=$ROOT"
echo "VEGA_TTS=$VEGA_TTS VEGA_TTS_QWEN3=$VEGA_TTS_QWEN3 VEGA_TTS_RVC=$VEGA_TTS_RVC"
echo "version=$(.venv/bin/python -c "from version import __version__; print(__version__)")"
echo "python=$(.venv/bin/python -c "import sys; print(sys.version.split()[0])")"
exec ./run.sh "$@"
