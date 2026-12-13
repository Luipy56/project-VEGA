#!/usr/bin/env bash
# Bootstrap the Pydantic AI GUI acceptance job into the logged-in Aqua session.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UID_N="$(id -u)"
LABEL="com.vega.gui-pydantic-acceptance"
PLIST="$HOME/Library/LaunchAgents/${LABEL}.plist"
OUT="$ROOT/artifacts/pydantic_ai_080"
mkdir -p "$OUT"
rm -f "$OUT/gui-acceptance.json" "$OUT/gui-run.log" "$OUT/gui-run.err"

PY="$ROOT/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
  echo "missing venv python" >&2
  exit 1
fi

cat >"$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>WorkingDirectory</key>
  <string>${ROOT}</string>
  <key>ProgramArguments</key>
  <array>
    <string>${PY}</string>
    <string>${ROOT}/scripts/gui_pydantic_acceptance.py</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>VEGA_AGENT_BACKEND</key>
    <string>pydantic_ai</string>
    <key>VEGA_VEMA_MOCK</key>
    <string>1</string>
    <key>VEGA_TEST_MODE</key>
    <string>1</string>
    <key>PATH</key>
    <string>/opt/homebrew/bin:/usr/bin:/bin</string>
  </dict>
  <key>StandardOutPath</key>
  <string>${OUT}/gui-run.log</string>
  <key>StandardErrorPath</key>
  <string>${OUT}/gui-run.err</string>
  <key>RunAtLoad</key>
  <true/>
  <key>AbandonProcessGroup</key>
  <true/>
</dict>
</plist>
EOF

launchctl bootout "gui/${UID_N}/${LABEL}" 2>/dev/null || true
launchctl bootstrap "gui/${UID_N}" "$PLIST"
echo "bootstrapped ${LABEL} in gui/${UID_N}"
# Wait for JSON report (Qwen turns can take several minutes)
for i in $(seq 1 180); do
  if [[ -f "$OUT/gui-acceptance.json" ]]; then
    echo "report ready after ${i}s"
    cat "$OUT/gui-acceptance.json"
    launchctl bootout "gui/${UID_N}/${LABEL}" 2>/dev/null || true
    exit 0
  fi
  sleep 2
done
echo "TIMEOUT waiting for gui-acceptance.json" >&2
tail -50 "$OUT/gui-run.log" >&2 || true
tail -50 "$OUT/gui-run.err" >&2 || true
launchctl bootout "gui/${UID_N}/${LABEL}" 2>/dev/null || true
exit 1
