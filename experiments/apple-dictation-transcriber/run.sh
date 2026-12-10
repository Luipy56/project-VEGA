#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
mkdir -p results

STAMP="$(date +%Y%m%d-%H%M%S)"
./scripts/probe_api.sh | tee "results/probe-${STAMP}.txt"

BIN="/tmp/vega-dictation-poc"
swiftc \
  Sources/DictationPoC/Compatibility.swift \
  Sources/DictationPoC/WakeGate.swift \
  Sources/DictationPoC/AnalyzerSession.swift \
  Sources/DictationPoC/main.swift \
  -o "$BIN" 2>"results/last-compile.err"

"$BIN" --self-test-wake | tee "results/wake-${STAMP}.txt"
set +e
"$BIN" "$@"
CODE=$?
set -e
echo "dictation-poc exit=$CODE" | tee -a "results/probe-${STAMP}.txt"
exit "$CODE"
