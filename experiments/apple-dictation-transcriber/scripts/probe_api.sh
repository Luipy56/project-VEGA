#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "=== host ==="
sw_vers
swift --version 2>&1 | head -2
echo "sdk: $(xcrun --show-sdk-version 2>/dev/null || echo unknown)"

echo "=== compile probe: DictationTranscriber ==="
cat >"$TMP/probe.swift" <<'SWIFT'
import Speech
import Foundation
print("Speech_import_ok")
print("macos", ProcessInfo.processInfo.operatingSystemVersionString)
#if canImport(Speech)
let _ = SFSpeechRecognizer.self
print("SFSpeechRecognizer_ok")
#endif
let _ = DictationTranscriber.self
print("DictationTranscriber_ok")
SWIFT

set +e
OUT="$(swiftc "$TMP/probe.swift" -o "$TMP/probe" 2>&1)"
CODE=$?
set -e
echo "$OUT"
if [[ $CODE -ne 0 ]]; then
  echo "RESULT: DictationTranscriber UNAVAILABLE on this SDK/OS (expected on macOS 15)"
  exit 0
fi
"$TMP/probe"
echo "RESULT: DictationTranscriber compile OK"
