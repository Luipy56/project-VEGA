#!/usr/bin/env bash
# Explicit optional setup for MLX Whisper (isolated worker). Never run from UI mode switches.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"

if [[ ! -d .venv ]]; then
  echo "Missing .venv — run ./install.sh first" >&2
  exit 1
fi
# shellcheck disable=SC1091
source .venv/bin/activate

MODEL="${VEGA_WHISPER_MODEL:-mlx-community/whisper-large-v3-turbo}"

echo "==> Installing optional Whisper dependencies"
python -m pip install -U pip
python -m pip install -r requirements-whisper.txt

echo "==> Verifying imports (worker process only; not loaded by VEGA UI at startup)"
python - <<'PY'
import sounddevice
import mlx_whisper
print("sounddevice", getattr(sounddevice, "__version__", "?"))
print("mlx_whisper OK")
PY

echo "==> Ensuring model weights for ${MODEL} (explicit download)"
# Allow download in this setup script only.
export VEGA_WHISPER_MODEL="$MODEL"
HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0 python - <<'PY'
import os
import time
import numpy as np
import mlx_whisper

model = os.environ.get("VEGA_WHISPER_MODEL", "mlx-community/whisper-large-v3-turbo")
print(f"Warming {model} …")
t0 = time.perf_counter()
silence = np.zeros(16000, dtype=np.float32)
mlx_whisper.transcribe(silence, path_or_hf_repo=model)
print(f"Model ready in {(time.perf_counter() - t0) * 1000:.0f} ms")
PY

echo
echo "Whisper setup complete."
echo "In VEGA: Settings → Speech Input → MLX Whisper."
echo "First Record→Stop after install still incurs model load latency in a short-lived worker."
echo "macOS Dictation remains the default and never loads Whisper."
