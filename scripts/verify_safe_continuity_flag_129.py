#!/usr/bin/env python3
"""Print effective vema.safe_session_continuity from the same merge path as Aqua.

Does not print tokens, URLs with credentials, or other secrets.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from main import load_config
    from context.maestro_client import VemaConfig
    from version import __version__

    cfg = load_config(ROOT / "config.toml")
    raw = (cfg.raw.get("vema") or {}) if hasattr(cfg, "raw") else {}
    # load_config may return a wrapper; tolerate Mapping-like
    if not raw and isinstance(cfg, dict):
        raw = cfg.get("vema") or {}
    vema = VemaConfig.from_mapping(raw if isinstance(raw, dict) else {})
    out = {
        "version": __version__,
        "safe_session_continuity": bool(vema.safe_session_continuity),
        "vema_enabled": bool(vema.enabled),
        "source": "load_config(config.toml ⊕ config.local.toml unless VEGA_TEST_MODE)",
    }
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
