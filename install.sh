#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"

echo "==> Checking Python (prefer 3.12 Homebrew)"
if [[ -x /opt/homebrew/bin/python3.12 ]]; then
  PY=/opt/homebrew/bin/python3.12
else
  PY="$(command -v python3)"
fi
echo "Using $PY ($("$PY" --version))"

echo "==> Creating venv"
"$PY" -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install -U pip
python -m pip install -r requirements.txt

echo "==> Verifying pywebview (native WKWebView UI)"
python - <<'PY'
import webview
print(f"pywebview {getattr(webview, '__version__', '?')} OK")
PY

echo "==> Checking Ollaya CLI"
if ! command -v ollaya >/dev/null 2>&1; then
  echo "Ollaya not found. Install with: curl -fsSL https://ollaya.dev/install.sh | sh"
  exit 1
fi
ollaya --version || true

echo "==> Ensuring Ollaya is serving on 127.0.0.1:11435"
if ! curl -fsS --max-time 2 http://127.0.0.1:11435/ >/dev/null 2>&1; then
  echo "Starting ollaya serve (project will reuse it; not killing existing services)"
  nohup ollaya serve >"$ROOT/.ollaya-serve.log" 2>&1 &
  echo $! >"$ROOT/.ollaya-serve.pid"
  for _ in $(seq 1 30); do
    if curl -fsS --max-time 1 http://127.0.0.1:11435/ >/dev/null 2>&1; then
      break
    fi
    sleep 0.5
  done
fi
curl -fsS http://127.0.0.1:11435/ || { echo "Ollaya did not become reachable"; exit 1; }
echo

echo "==> Pulling laya:multilingual (explicit setup; decide will not download)"
ollaya pull laya:multilingual

echo "==> Versions"
python - <<'PY'
import platform
import webview
print("python", platform.python_version())
print("pywebview", getattr(webview, "__version__", "?"))
PY
ollaya --version || true
curl -fsS http://127.0.0.1:11435/api/version || true
echo
echo "Install complete. Run: ./run.sh"
echo "Input (default): type or use macOS Dictation into the Command field."
echo "Optional Whisper: ./install-whisper.sh then Settings → Speech Input → MLX Whisper."
echo "Automation: grant Apple Events to the terminal/IDE that launches Python when prompted."
