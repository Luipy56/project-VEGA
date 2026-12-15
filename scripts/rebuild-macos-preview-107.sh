#!/usr/bin/env bash
# Build Finder-launchable "VEGA 0.0.107 Preview.app" for human acceptance.
# Does NOT replace ~/Applications/VEGA.app or ~/Desktop/VEGA.app (stable 0.0.106).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"
PY="${ROOT}/.venv/bin/python"
BUILD="${ROOT}/packaging/macos-preview-107"
APP="${BUILD}/VEGA 0.0.107 Preview.app"
ICONSET="${BUILD}/AppIcon.iconset"
STAGE_DIR="${HOME}/Applications"
DEST="${STAGE_DIR}/VEGA 0.0.107 Preview.app"

if [[ ! -x "$PY" ]]; then
  echo "Missing venv python" >&2
  exit 1
fi

# Ensure approved Reference B is available in the voice-lab cache (do not touch excerpt_01).
REF_CACHE="${HOME}/Library/Caches/vega-voice-lab/refs"
REF_SRC="${ROOT}/assets/tts-refs"
mkdir -p "$REF_CACHE"
if [[ -f "${REF_SRC}/excerpt_01b_v1.wav" ]]; then
  cp -f "${REF_SRC}/excerpt_01b_v1.wav" "${REF_CACHE}/excerpt_01b_v1.wav"
  cp -f "${REF_SRC}/excerpt_01b_v1.txt" "${REF_CACHE}/excerpt_01b_v1.txt"
  cp -f "${REF_SRC}/excerpt_01b_v1.PROVENANCE.txt" "${REF_CACHE}/excerpt_01b_v1.PROVENANCE.txt" 2>/dev/null || true
  echo "Reference B synced -> ${REF_CACHE}/excerpt_01b_v1.wav"
fi

mkdir -p "${BUILD}/resources" "$ICONSET" \
  "${APP}/Contents/MacOS" "${APP}/Contents/Resources"

export VEGA_PACKAGING_ROOT="${BUILD}"
"$PY" - <<'PY'
from pathlib import Path
import math
import os
from PIL import Image, ImageDraw

out_dir = Path(os.environ["VEGA_PACKAGING_ROOT"]) / "AppIcon.iconset"
out_dir.mkdir(parents=True, exist_ok=True)

def render(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    margin = max(1, size // 40)
    radius = max(2, size * 8 // 200)
    # Distinct preview chrome (dark blue-green) vs stable black icon.
    draw.rounded_rectangle(
        [margin, margin, size - 1 - margin, size - 1 - margin],
        radius=radius,
        fill=(8, 28, 48, 255),
    )
    cx = cy = size / 2.0
    r_ring = size * 76 / 200.0
    sw = max(1, int(round(size * 2 / 200.0)))
    draw.ellipse(
        [cx - r_ring, cy - r_ring, cx + r_ring, cy + r_ring],
        outline=(40, 140, 180, 255),
        width=sw,
    )
    stroke = max(2, int(round(size * 9 / 200.0)))
    r_arc = size * 66 / 200.0
    green = (0, 237, 134, 255)

    def draw_arc(rotation_deg: float) -> None:
        start = -90.0 + rotation_deg
        span = 140.0
        steps = max(32, size // 3)
        pts = []
        for i in range(steps + 1):
            a = math.radians(start + span * i / steps)
            pts.append((cx + r_arc * math.cos(a), cy + r_arc * math.sin(a)))
        draw.line(pts, fill=green, width=stroke, joint="curve")

    for rot in (-10.0, 110.0, 230.0):
        draw_arc(rot)
    s = size / 200.0
    draw.rectangle([60 * s, 85 * s, 90 * s, 100 * s], fill=green)
    draw.rectangle([110 * s, 85 * s, 140 * s, 100 * s], fill=green)
    return img

for name, px in [
    ("icon_16x16.png", 16),
    ("icon_16x16@2x.png", 32),
    ("icon_32x32.png", 32),
    ("icon_32x32@2x.png", 64),
    ("icon_128x128.png", 128),
    ("icon_128x128@2x.png", 256),
    ("icon_256x256.png", 256),
    ("icon_256x256@2x.png", 512),
    ("icon_512x512.png", 512),
    ("icon_512x512@2x.png", 1024),
]:
    render(px).save(out_dir / name, "PNG")
print("preview iconset ready")
PY

rm -f "${APP}/Contents/Resources/AppIcon.icns"
iconutil -c icns "$ICONSET" -o "${APP}/Contents/Resources/AppIcon.icns"
VER="$("$PY" -c 'from version import __version__; print(__version__)')"

cat > "${APP}/Contents/MacOS/VEGA" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
CONTENTS="$(cd "$(dirname "$0")/.." && pwd)"
ROOT_FILE="$CONTENTS/Resources/ProjectRoot"
if [[ -f "$ROOT_FILE" ]]; then
  ROOT="$(tr -d '\r\n' < "$ROOT_FILE")"
else
  echo "Missing ProjectRoot" >&2
  exit 1
fi
cd "$ROOT"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"
# Preview identity for logs / prefs isolation hints
export VEGA_APP_FLAVOR="preview-0.0.107"
LOG_DIR="$ROOT/logs/$(date +%Y-%m-%d)"
mkdir -p "$LOG_DIR"
exec >>"$LOG_DIR/launcher-preview-107.log" 2>&1
echo "$(date '+%Y-%m-%d %H:%M:%S') PREVIEW launch ROOT=$ROOT"
if [[ ! -x "$ROOT/run.sh" ]]; then
  osascript -e 'display alert "VEGA 0.0.107 Preview" message "Cannot find run.sh for preview ProjectRoot." as critical' || true
  exit 1
fi
exec "$ROOT/run.sh"
EOF
chmod +x "${APP}/Contents/MacOS/VEGA"
printf '%s\n' "$ROOT" > "${APP}/Contents/Resources/ProjectRoot"

cat > "${APP}/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>en</string>
  <key>CFBundleDisplayName</key>
  <string>VEGA 0.0.107 Preview</string>
  <key>CFBundleExecutable</key>
  <string>VEGA</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundleIdentifier</key>
  <string>de.amvara.vega.preview107</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>VEGA 0.0.107 Preview</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>${VER}</string>
  <key>CFBundleVersion</key>
  <string>${VER}-preview</string>
  <key>LSMinimumSystemVersion</key>
  <string>13.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>NSMicrophoneUsageDescription</key>
  <string>VEGA Preview needs the microphone for Always Listening and dictation.</string>
  <key>NSSpeechRecognitionUsageDescription</key>
  <string>VEGA Preview uses on-device speech recognition for voice commands.</string>
</dict>
</plist>
EOF
printf 'APPL????' > "${APP}/Contents/PkgInfo"

# Install preview beside stable — never overwrite VEGA.app
mkdir -p "$STAGE_DIR"
rm -rf "$DEST"
cp -R "$APP" "$DEST"
LSREG="/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
[[ -x "$LSREG" ]] && "$LSREG" -f "$DEST" || true

# Also stage under Archives for drag-to-Desktop if desired
ARCH="$HOME/Archives/vega-consolidation/phase-0.0.107/VEGA 0.0.107 Preview.app"
mkdir -p "$(dirname "$ARCH")"
rm -rf "$ARCH"
cp -R "$APP" "$ARCH"

echo "Preview installed (stable VEGA.app untouched):"
echo "  $DEST"
echo "  $ARCH"
echo "ProjectRoot -> $ROOT"
echo "Spotlight: Cmd+Space → VEGA 0.0.107 Preview"
