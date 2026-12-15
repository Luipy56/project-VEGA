#!/usr/bin/env bash
# Build VEGA.app + install to ~/Applications and ~/Desktop (Spotlight / Cmd+Space).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"
PY="${ROOT}/.venv/bin/python"
ICON_SRC="${1:-${ROOT}/packaging/macos/resources/vega-icon.svg}"
BUILD="${ROOT}/packaging/macos"
APP="${BUILD}/VEGA.app"
ICONSET="${BUILD}/AppIcon.iconset"

if [[ ! -x "$PY" ]]; then
  echo "Missing venv python — run ./install.sh first" >&2
  exit 1
fi
if [[ ! -f "$ICON_SRC" ]]; then
  echo "Icon not found: $ICON_SRC" >&2
  exit 1
fi

mkdir -p "${BUILD}/resources" "$ICONSET" \
  "${APP}/Contents/MacOS" "${APP}/Contents/Resources"
if [[ "$ICON_SRC" != "${BUILD}/resources/vega-icon.svg" ]]; then
  cp "$ICON_SRC" "${BUILD}/resources/vega-icon.svg"
fi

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
    draw.rounded_rectangle(
        [margin, margin, size - 1 - margin, size - 1 - margin],
        radius=radius,
        fill=(3, 6, 9, 255),
    )
    cx = cy = size / 2.0
    r_ring = size * 76 / 200.0
    sw = max(1, int(round(size * 2 / 200.0)))
    draw.ellipse(
        [cx - r_ring, cy - r_ring, cx + r_ring, cy + r_ring],
        outline=(20, 60, 72, 255),
        width=sw,
    )
    stroke = max(2, int(round(size * 9 / 200.0)))
    r_arc = size * 66 / 200.0
    green = (0, 237, 134, 255)

    def draw_arc(rotation_deg: float) -> None:
        # Base path in SVG starts near top and sweeps ~140°; rotate whole path.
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

files = [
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
]
for name, px in files:
    render(px).save(out_dir / name, "PNG")
(Path(os.environ["VEGA_PACKAGING_ROOT"]) / "resources" / "vega-icon-1024.png").write_bytes(
    (out_dir / "icon_512x512@2x.png").read_bytes()
)
print("iconset ready")
PY

rm -f "${APP}/Contents/Resources/AppIcon.icns"
iconutil -c icns "$ICONSET" -o "${APP}/Contents/Resources/AppIcon.icns"

# Version from version.py
VER="$("$PY" -c 'from version import __version__; print(__version__)')"

cat > "${APP}/Contents/MacOS/VEGA" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
CONTENTS="$(cd "$(dirname "$0")/.." && pwd)"
ROOT_FILE="$CONTENTS/Resources/ProjectRoot"
if [[ -f "$ROOT_FILE" ]]; then
  ROOT="$(tr -d '\r\n' < "$ROOT_FILE")"
else
  ROOT="$(cd "$(dirname "$0")/../../../../.." && pwd)"
fi
cd "$ROOT"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"
LOG_DIR="$ROOT/logs/$(date +%Y-%m-%d)"
mkdir -p "$LOG_DIR"
exec >>"$LOG_DIR/launcher.log" 2>&1
echo "$(date '+%Y-%m-%d %H:%M:%S') launch ROOT=$ROOT"
if [[ ! -x "$ROOT/run.sh" ]]; then
  osascript -e 'display alert "VEGA" message "Cannot find VEGA run.sh (ProjectRoot)." as critical' || true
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
  <string>VEGA</string>
  <key>CFBundleExecutable</key>
  <string>VEGA</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundleIdentifier</key>
  <string>de.amvara.vega</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>VEGA</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>${VER}</string>
  <key>CFBundleVersion</key>
  <string>${VER}</string>
  <key>LSMinimumSystemVersion</key>
  <string>13.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>NSMicrophoneUsageDescription</key>
  <string>VEGA needs the microphone for Always Listening and dictation.</string>
  <key>NSSpeechRecognitionUsageDescription</key>
  <string>VEGA uses on-device speech recognition for voice commands.</string>
</dict>
</plist>
EOF
printf 'APPL????' > "${APP}/Contents/PkgInfo"

# Install (set VEGA_APP_STAGE_ONLY=1 to build without replacing Finder apps)
if [[ "${VEGA_APP_STAGE_ONLY:-0}" == "1" ]]; then
  STAGE_DIR="${VEGA_APP_STAGE_DIR:-${ROOT}/packaging/macos/staged}"
  mkdir -p "$STAGE_DIR"
  rm -rf "${STAGE_DIR}/VEGA.app"
  cp -R "$APP" "${STAGE_DIR}/VEGA.app"
  echo "STAGED (not installed):"
  echo "  ${STAGE_DIR}/VEGA.app"
  echo "  ProjectRoot -> $ROOT"
else
  mkdir -p "${HOME}/Applications"
  rm -rf "${HOME}/Applications/VEGA.app" "${HOME}/Desktop/VEGA.app"
  cp -R "$APP" "${HOME}/Applications/VEGA.app"
  cp -R "$APP" "${HOME}/Desktop/VEGA.app"
  LSREG="/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
  [[ -x "$LSREG" ]] && "$LSREG" -f "${HOME}/Applications/VEGA.app" || true
  [[ -x "$LSREG" ]] && "$LSREG" -f "${HOME}/Desktop/VEGA.app" || true
  echo "Installed:"
  echo "  ${HOME}/Applications/VEGA.app"
  echo "  ${HOME}/Desktop/VEGA.app"
fi

# Do not commit generated .app / iconset noise — keep sources + script
cat > "${ROOT}/scripts/install-desktop-app.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
exec bash "$ROOT/scripts/rebuild-macos-app.sh" "$@"
EOF
chmod +x "${ROOT}/scripts/install-desktop-app.sh"

# .gitignore packaging artifacts
GITIGNORE="${ROOT}/.gitignore"
if [[ -f "$GITIGNORE" ]] && ! grep -q 'packaging/macos/VEGA.app' "$GITIGNORE" 2>/dev/null; then
  cat >> "$GITIGNORE" <<'EOF'

# Generated macOS app (rebuild with scripts/rebuild-macos-app.sh)
packaging/macos/VEGA.app/
packaging/macos/AppIcon.iconset/
EOF
fi

if [[ "${VEGA_APP_STAGE_ONLY:-0}" != "1" ]]; then
  echo "Spotlight: Cmd+Space → VEGA"
fi
