#!/usr/bin/env python3
"""Opaque Aqua capture harness for GUI 3.0 validation artifacts.

Launches VEGA with vibrancy disabled (screencapture-friendly), then writes:
  docs/gui-3.0/validation/interaction-idle.png
  docs/gui-3.0/validation/companion.png
  docs/gui-3.0/validation/settings.png

Not a substitute for interactive Manual Aqua (drag / morph / Reduced Motion).
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import webview
from Quartz import (
    CGImageDestinationAddImage,
    CGImageDestinationCreateWithURL,
    CGImageDestinationFinalize,
    CGRectNull,
    CGWindowListCopyWindowInfo,
    CGWindowListCreateImage,
    kCGNullWindowID,
    kCGWindowImageBoundsIgnoreFraming,
    kCGWindowListOptionIncludingWindow,
    kCGWindowListOptionOnScreenOnly,
)
from Foundation import NSURL

from main import CommandService, load_config
import ui as ui_mod

OUT = ROOT / "docs" / "gui-3.0" / "validation"
OUT.mkdir(parents=True, exist_ok=True)

_orig_create = webview.create_window

COMPANION_JS = """
(function(){
  const btn = document.getElementById('companion-btn');
  if (btn) btn.click();
  return document.body.getAttribute('data-presentation') || '';
})()
"""

SETTINGS_JS = """
(function(){
  // Expand back to Interaction if still in Companion, then open Settings.
  const expand = document.getElementById('companion-btn');
  const mode = document.body.getAttribute('data-presentation') || '';
  if (mode === 'companion' || mode === 'collapsing') {
    document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
  }
  const btn = document.getElementById('settings-btn');
  if (btn) btn.click();
  const panel = document.getElementById('settings-panel');
  const backdrop = document.getElementById('settings-backdrop');
  if (panel) panel.hidden = false;
  if (backdrop) backdrop.hidden = false;
  return !!(panel && panel.hidden === false);
})()
"""


def find_vega_window_id():
    wins = CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly, kCGNullWindowID)
    for w in wins:
        name = w.get("kCGWindowName") or ""
        owner = w.get("kCGWindowOwnerName") or ""
        b = w.get("kCGWindowBounds") or {}
        if owner == "Python" and "VEGA" in name:
            return int(w["kCGWindowNumber"]), b
        if owner == "Python" and int(b.get("Height") or 0) >= 120 and int(b.get("Width") or 0) >= 120:
            return int(w["kCGWindowNumber"]), b
    return None, None


def save_window_image(path: Path) -> bool:
    wid, bounds = find_vega_window_id()
    if wid is None:
        print("no window id", flush=True)
        return False
    image = CGWindowListCreateImage(
        CGRectNull,
        kCGWindowListOptionIncludingWindow,
        wid,
        kCGWindowImageBoundsIgnoreFraming,
    )
    if image is None:
        print(f"CGWindowListCreateImage failed for {wid}", flush=True)
        rc = subprocess.run(["screencapture", "-x", "-l", str(wid), str(path)], check=False)
        print(f"screencapture -l rc={rc.returncode}", flush=True)
        return path.exists() and path.stat().st_size > 1000
    url = NSURL.fileURLWithPath_(str(path))
    dest = CGImageDestinationCreateWithURL(url, "public.png", 1, None)
    CGImageDestinationAddImage(dest, image, None)
    ok = CGImageDestinationFinalize(dest)
    size = path.stat().st_size if path.exists() else 0
    print(f"cgimage wid={wid} ok={ok} bounds={bounds} size={size} path={path.name}", flush=True)
    return bool(ok) and size > 1000


def create_window(*args, **kwargs):
    kwargs = dict(kwargs)
    kwargs["transparent"] = False
    kwargs["vibrancy"] = False
    kwargs["background_color"] = "#1c1f23"
    window = _orig_create(*args, **kwargs)

    def _shot_sequence(_=None):
        def run():
            try:
                time.sleep(2.4)
                ok_idle = save_window_image(OUT / "interaction-idle.png")
                print("interaction_idle_ok", ok_idle, flush=True)

                try:
                    print("companion_js", window.evaluate_js(COMPANION_JS), flush=True)
                except Exception as exc:
                    print("companion_js failed", exc, flush=True)
                # Wait for morph settle (TRANSITION_MS=480) + chrome apply.
                settled = False
                for _ in range(20):
                    time.sleep(0.15)
                    try:
                        mode = window.evaluate_js(
                            "document.body.getAttribute('data-presentation') || ''"
                        )
                    except Exception:
                        mode = ""
                    if mode == "companion":
                        settled = True
                        break
                print("companion_settled", settled, "mode", mode, flush=True)
                time.sleep(0.35)
                ok_comp = save_window_image(OUT / "companion.png")
                print("companion_ok", ok_comp, flush=True)

                try:
                    # Escape / expand back, then settings.
                    window.evaluate_js(
                        "(function(){ document.body.dispatchEvent("
                        "new KeyboardEvent('keydown', {key:'Escape', bubbles:true, cancelable:true}));"
                        " return document.body.getAttribute('data-presentation'); })()"
                    )
                except Exception as exc:
                    print("escape failed", exc, flush=True)
                time.sleep(1.0)
                try:
                    print("settings_js", window.evaluate_js(SETTINGS_JS), flush=True)
                except Exception as exc:
                    print("settings_js failed", exc, flush=True)
                time.sleep(0.8)
                ok_set = save_window_image(OUT / "settings.png")
                print("settings_ok", ok_set, flush=True)
            finally:
                try:
                    for w in list(webview.windows):
                        try:
                            w.destroy()
                        except Exception:
                            pass
                finally:
                    os._exit(0)

        threading.Thread(target=run, daemon=True).start()

    try:
        window.events.loaded += _shot_sequence
    except Exception:
        _shot_sequence()
    return window


webview.create_window = create_window


def main() -> int:
    cfg = load_config()
    service = CommandService(cfg)
    return ui_mod.run_app(service) or 0


if __name__ == "__main__":
    raise SystemExit(main())
