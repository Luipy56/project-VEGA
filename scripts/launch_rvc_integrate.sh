#!/usr/bin/env bash
# Launch VEGA Aqua from the RVC integration worktree only.
# Do NOT use Desktop/Applications VEGA.app (those point at dirty main).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export VEGA_TTS="${VEGA_TTS:-1}"
export VEGA_TTS_RVC="${VEGA_TTS_RVC:-1}"
echo "LAUNCH_ROOT=$ROOT"
echo "VEGA_TTS=$VEGA_TTS VEGA_TTS_RVC=$VEGA_TTS_RVC"
echo "version=$(.venv/bin/python -c "from version import __version__; print(__version__)")"
exec ./run.sh "$@"
