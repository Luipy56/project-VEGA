#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/native/VegaListener"
swift build -c release
BIN="$(swift build -c release --show-bin-path)/vega-listener"
mkdir -p "$ROOT/bin"
cp "$BIN" "$ROOT/bin/vega-listener"
echo "Installed $ROOT/bin/vega-listener"

# Pack a tiny .app so TCC prompts attach to VegaListener (not a naked CLI).
APP="$ROOT/bin/VegaListener.app"
mkdir -p "$APP/Contents/MacOS"
cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleIdentifier</key>
  <string>de.amvara.projectvega.listener</string>
  <key>CFBundleName</key>
  <string>VegaListener</string>
  <key>CFBundleDisplayName</key>
  <string>VegaListener</string>
  <key>CFBundleExecutable</key>
  <string>vega-listener</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>LSMinimumSystemVersion</key>
  <string>14.0</string>
  <key>NSMicrophoneUsageDescription</key>
  <string>VEGA Always Listening needs the microphone for on-device wake-word detection.</string>
  <key>NSSpeechRecognitionUsageDescription</key>
  <string>VEGA Always Listening uses on-device speech recognition to detect the wake phrase VEGA.</string>
</dict>
</plist>
PLIST
cp "$ROOT/bin/vega-listener" "$APP/Contents/MacOS/vega-listener"
chmod 755 "$APP/Contents/MacOS/vega-listener"
echo "Installed $APP"

