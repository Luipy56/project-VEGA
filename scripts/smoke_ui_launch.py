#!/usr/bin/env python3
"""Launch VEGA UI briefly and exit cleanly if Cocoa starts without abort."""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import webview
from main import CommandService, load_config
import ui as ui_mod

_orig_create = webview.create_window


def create_window(*args, **kwargs):
    window = _orig_create(*args, **kwargs)

    def _schedule_quit(_=None):
        def _quit():
            # Allow loaded handlers (menu bar) to run first.
            time.sleep(2.0)
            try:
                for w in list(webview.windows):
                    try:
                        w.destroy()
                    except Exception:
                        pass
            finally:
                os._exit(0)

        threading.Thread(target=_quit, daemon=True).start()

    try:
        window.events.loaded += _schedule_quit
    except Exception:
        _schedule_quit()
    return window


webview.create_window = create_window


def main() -> int:
    cfg = load_config()
    service = CommandService(cfg)
    return ui_mod.run_app(service) or 0


if __name__ == "__main__":
    raise SystemExit(main())
