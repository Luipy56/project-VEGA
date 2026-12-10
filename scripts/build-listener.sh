#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/native/VegaListener"
swift build -c release
BIN="$(swift build -c release --show-bin-path)/vega-listener"
mkdir -p "$ROOT/bin"
cp "$BIN" "$ROOT/bin/vega-listener"
echo "Installed $ROOT/bin/vega-listener"
