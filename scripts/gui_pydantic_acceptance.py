#!/usr/bin/env python3
"""Aqua GUI acceptance for Pydantic AI (mocked VEMA, local Qwen).

Does not change the committed default backend. Opt-in via env:

    VEGA_AGENT_BACKEND=pydantic_ai
    VEGA_VEMA_MOCK=1
    VEGA_TEST_MODE=1

Launch from the user Aqua session (LaunchAgent), not a raw SSH TTY.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("VEGA_AGENT_BACKEND", "pydantic_ai")
os.environ.setdefault("VEGA_VEMA_MOCK", "1")
os.environ.setdefault("VEGA_TEST_MODE", "1")
os.environ.pop("VEGA_ALLOW_LIVE_VEMA", None)

OUT = ROOT / "artifacts" / "pydantic_ai_080"
OUT.mkdir(parents=True, exist_ok=True)

TURNS = [
    ("general", "What is VEGA, in one sentence?"),
    ("followup", "What did you just say?"),
    ("helio_work", "Investigate Helio-3 The Lab. Read-only."),
    ("helio_status", "Has that investigation finished?"),
    ("rtf_work", "What is happening with RTF.de?"),
    ("helio_return", "Go back to the Helio-3 investigation."),
    ("safari", "Open Safari"),
    ("list_sessions", "How many Maestro sessions exist?"),
]


def _thermal() -> str:
    try:
        r = subprocess.run(
            ["osascript", "-e", 'do shell script "pmset -g therm"'],
            capture_output=True,
            text=True,
            timeout=8,
        )
        text = (r.stdout or r.stderr or "").strip()
        return text[:400] if text else "thermal n/a"
    except Exception as exc:  # noqa: BLE001
        return f"thermal error: {exc}"


def _aqua_ok() -> bool:
    try:
        from AppKit import NSApplication  # noqa: F401
        from Foundation import NSThread

        return bool(NSThread.isMainThread() or True)
    except Exception:
        return False


def main() -> int:
    started = time.time()
    report: dict = {
        "version": None,
        "backend_env": os.environ.get("VEGA_AGENT_BACKEND"),
        "vema_mock": os.environ.get("VEGA_VEMA_MOCK"),
        "test_mode": os.environ.get("VEGA_TEST_MODE"),
        "aqua": False,
        "thermal_start": _thermal(),
        "turns": [],
        "ok": False,
    }
    try:
        from version import __version__

        report["version"] = __version__
    except Exception:
        report["version"] = "?"

    # Aqua / WindowServer presence
    try:
        from AppKit import NSWorkspace

        ws = NSWorkspace.sharedWorkspace()
        report["aqua"] = ws is not None and bool(ws.frontmostApplication())
        report["frontmost"] = str(ws.frontmostApplication())
    except Exception as exc:  # noqa: BLE001
        report["aqua_error"] = str(exc)

    import webview
    from context.agent_local_client import agent_backend_name
    from context.pydantic_ai_backend import reset_pydantic_ai_session
    from main import CommandService, load_config
    import ui as ui_mod

    cfg = load_config()
    report["config_backend"] = agent_backend_name(getattr(cfg, "raw", None))
    reset_pydantic_ai_session()

    api_box: dict = {}
    orig_create = webview.create_window

    def create_window(*args, **kwargs):
        window = orig_create(*args, **kwargs)

        def _drive(_=None):
            def _run():
                time.sleep(2.5)
                api = None
                for _try in range(20):
                    api = api_box.get("api")
                    if api is not None:
                        break
                    time.sleep(0.2)
                if api is None:
                    report["error"] = "VegaApi not captured"
                    _write(report)
                    os._exit(2)
                try:
                    boot = api.bootstrap()
                    report["bootstrap"] = {
                        k: boot.get(k)
                        for k in (
                            "version",
                            "version_label",
                            "model",
                            "base_url",
                            "ollaya_ok",
                            "model_ok",
                        )
                        if k in boot
                    }
                    from context.pydantic_ai_backend import (
                        active_pydantic_conversation_id,
                    )

                    for tid, text in TURNS:
                        t0 = time.perf_counter()
                        out = api.submit(text, False)
                        elapsed = (time.perf_counter() - t0) * 1000.0
                        try:
                            from context.pydantic_ai_backend import last_pydantic_tool_log

                            tools = last_pydantic_tool_log()
                        except Exception:
                            tools = []
                        row = {
                            "id": tid,
                            "input": text,
                            "state": out.get("state"),
                            "intent": out.get("intent"),
                            "route": out.get("route"),
                            "result": str(out.get("result_text") or out.get("response_text") or "")[:500],
                            "elapsed_ms": round(elapsed, 1),
                            "tools": [t[0] for t in tools] if tools else [],
                            "tool_log": [
                                {
                                    "tool": t[0],
                                    "args": t[1],
                                    "out": str(t[2])[:400],
                                }
                                for t in (tools or [])
                            ],
                            "conversation_id": active_pydantic_conversation_id(),
                        }
                        report["turns"].append(row)
                        print("TURN", tid, row["state"], row["tools"], flush=True)
                    report["conversation_id"] = active_pydantic_conversation_id()
                    report["ok"] = _score(report)
                except Exception as exc:  # noqa: BLE001
                    report["error"] = str(exc)
                    report["ok"] = False
                report["thermal_end"] = _thermal()
                report["elapsed_s"] = round(time.time() - started, 1)
                _write(report)
                time.sleep(0.4)
                try:
                    for w in list(webview.windows):
                        try:
                            w.destroy()
                        except Exception:
                            pass
                finally:
                    os._exit(0 if report.get("ok") else 1)

            threading.Thread(target=_run, daemon=True).start()

        try:
            window.events.loaded += _drive
        except Exception:
            _drive()
        return window

    webview.create_window = create_window

    orig_run = ui_mod.run_app

    def run_app(service):
        # Capture api after run_app builds it: wrap VegaApi assignment via hook
        real_run = orig_run.__wrapped__ if hasattr(orig_run, "__wrapped__") else orig_run
        # Patch VegaApi class to stash instances
        orig_init = ui_mod.VegaApi.__init__

        def _init(self, *a, **k):
            orig_init(self, *a, **k)
            api_box["api"] = self

        ui_mod.VegaApi.__init__ = _init  # type: ignore[method-assign]
        return orig_run(service)

    ui_mod.run_app = run_app  # type: ignore[assignment]

    service = CommandService(cfg)
    try:
        return ui_mod.run_app(service) or 0
    except Exception as exc:  # noqa: BLE001
        report["error"] = f"run_app failed: {exc}"
        report["thermal_end"] = _thermal()
        _write(report)
        return 1


def _score(report: dict) -> bool:
    turns = {t["id"]: t for t in report.get("turns") or []}
    if set(turns) != {t[0] for t in TURNS}:
        report["score_fail"] = "missing turns"
        return False
    if "maestro_work" in turns["safari"].get("tools", []):
        report["score_fail"] = "safari dispatched maestro_work"
        return False
    if "safari" not in turns["safari"].get("result", "").casefold() and "cannot open" not in turns["safari"].get("result", "").casefold():
        # still ok if limitation mentioned
        if "maestro" in turns["safari"].get("result", "").casefold() and "investigat" in turns["safari"].get("result", "").casefold():
            report["score_fail"] = "safari looked like work"
            return False
    if "maestro_work" not in turns["helio_work"].get("tools", []):
        report["score_fail"] = "helio did not call maestro_work"
        return False
    if "maestro_work" not in turns["rtf_work"].get("tools", []):
        report["score_fail"] = "rtf did not call maestro_work"
        return False
    helio_ids = [
        str(item.get("args", {}).get("prompt") or "")
        for item in turns["helio_work"].get("tool_log") or []
        if item.get("tool") == "maestro_work"
    ]
    report["helio_prompts"] = helio_ids
    # Duplicate work in a single turn
    for tid in ("helio_work", "rtf_work"):
        names = turns[tid].get("tools") or []
        if names.count("maestro_work") > 1:
            # host may suppress second; fail only if two non-duplicate successes
            dups = [
                x
                for x in (turns[tid].get("tool_log") or [])
                if x.get("tool") == "maestro_work" and "duplicate_suppressed" not in str(x.get("out"))
            ]
            if len(dups) > 1:
                report["score_fail"] = f"duplicate work on {tid}"
                return False
    return True


def _write(report: dict) -> None:
    path = OUT / "gui-acceptance.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("WROTE", path, "ok=", report.get("ok"), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
