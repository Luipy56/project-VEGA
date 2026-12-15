#!/usr/bin/env bash
# Copy gitignored local prefs into a release dump so voice backends survive upgrades.
set -euo pipefail
SRC="${1:?source tree with config.local.toml}"
DEST="${2:?destination release tree}"
if [[ ! -f "$SRC/config.local.toml" ]]; then
  echo "ERROR: missing $SRC/config.local.toml (TTS prefs will silently fall back to Apple say)" >&2
  exit 1
fi
cp -f "$SRC/config.local.toml" "$DEST/config.local.toml"
# Ensure Reference B cache exists when source ships excerpt_01b_v1 assets
REF_CACHE="${HOME}/Library/Caches/vega-voice-lab/refs"
REF_SRC="${SRC}/assets/tts-refs"
mkdir -p "$REF_CACHE"
if [[ -f "${REF_SRC}/excerpt_01b_v1.wav" ]]; then
  cp -f "${REF_SRC}/excerpt_01b_v1.wav" "${REF_CACHE}/excerpt_01b_v1.wav"
  cp -f "${REF_SRC}/excerpt_01b_v1.txt" "${REF_CACHE}/excerpt_01b_v1.txt"
  cp -f "${REF_SRC}/excerpt_01b_v1.PROVENANCE.txt" "${REF_CACHE}/excerpt_01b_v1.PROVENANCE.txt" 2>/dev/null || true
fi
if ! grep -qE '^\[tts_qwen3\]' "$DEST/config.local.toml"; then
  echo "ERROR: [tts_qwen3] missing in copied config.local.toml" >&2
  exit 1
fi
# Require enabled = true inside [tts_qwen3] before the next section
if ! python3 - "$DEST/config.local.toml" <<'PY'
from pathlib import Path
import sys
text = Path(sys.argv[1]).read_text(encoding="utf-8")
section = None
enabled = None
for line in text.splitlines():
    s = line.strip()
    if s.startswith("[") and s.endswith("]"):
        section = s[1:-1].strip()
        continue
    if section == "tts_qwen3" and s.startswith("enabled"):
        enabled = s.split("=", 1)[1].strip().lower()
        break
if enabled != "true":
    raise SystemExit(f"tts_qwen3.enabled={enabled!r}, want true")
print("ok tts_qwen3.enabled=true")
PY
then
  echo "ERROR: [tts_qwen3] enabled != true in $DEST/config.local.toml" >&2
  exit 1
fi
echo "Copied config.local.toml -> $DEST (tts_qwen3 enabled)"
