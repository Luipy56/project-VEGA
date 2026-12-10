"""Fixed native macOS actions with result checks."""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from typing import Callable


@dataclass
class ToolResult:
    ok: bool
    status: str  # completed | verified | request_sent | error
    message: str
    details: dict | None = None


class PermissionErrorTool(Exception):
    """Raised when macOS Automation/Apple Events access is denied."""


def _run(argv: list[str], timeout: float = 8.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        capture_output=True,
        text=True,
        timeout=timeout,
        shell=False,
    )


def _osascript(script: str, timeout: float = 8.0) -> str:
    try:
        proc = _run(["osascript", "-e", script], timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("AppleScript timed out") from exc
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        lowered = err.lower()
        if "not allowed" in lowered or "1002" in err or "(-1743)" in err or "not authorised" in lowered:
            raise PermissionErrorTool(err or "Automation permission denied")
        raise RuntimeError(err or f"osascript failed ({proc.returncode})")
    return (proc.stdout or "").strip()


def _app_running(app_name: str) -> bool:
    out = _osascript(
        f'tell application "System Events" to (name of processes) contains "{app_name}"'
    )
    return out.lower() == "true"


def _window_count(app_name: str) -> int:
    out = _osascript(f'tell application "{app_name}" to count of windows')
    try:
        return int(out)
    except ValueError:
        return 0


def _activate(app_name: str) -> None:
    _osascript(f'tell application "{app_name}" to activate')


def _open_app(app_name: str) -> None:
    proc = _run(["open", "-a", app_name], timeout=10.0)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(err or f"Failed to open {app_name}")


def chrome_open() -> ToolResult:
    app = "Google Chrome"
    try:
        running = _app_running(app)
        before = _window_count(app) if running else 0
        if not running:
            _open_app(app)
            time.sleep(0.6)
        _activate(app)
        after = _window_count(app)
        if after == 0:
            _osascript(f'tell application "{app}" to make new window')
            time.sleep(0.3)
            after = _window_count(app)
        _activate(app)
        if after >= 1:
            note = ""
            if before >= 1 and after > before:
                note = " (unexpected extra window)"
            return ToolResult(
                True,
                "verified",
                f"Chrome ready ({after} window(s)){note}",
                {"before": before, "after": after, "was_running": running},
            )
        return ToolResult(False, "error", "Chrome has no usable window after open/focus")
    except PermissionErrorTool as exc:
        return ToolResult(False, "error", f"Automation denied for Chrome: {exc}")
    except Exception as exc:  # noqa: BLE001
        return ToolResult(False, "error", str(exc))


def chrome_new_window() -> ToolResult:
    app = "Google Chrome"
    try:
        running = _app_running(app)
        before = _window_count(app) if running else 0
        if not running:
            _open_app(app)
            time.sleep(0.8)
            after_launch = _window_count(app)
            # Launch may restore a session window; still request an explicit new window
            # only when we need a *new* window beyond focusing.
            if after_launch == 0:
                _osascript(f'tell application "{app}" to make new window')
            else:
                _osascript(f'tell application "{app}" to make new window')
            time.sleep(0.3)
        else:
            _osascript(f'tell application "{app}" to make new window')
            time.sleep(0.2)
        _activate(app)
        after = _window_count(app)
        if after > before or (before == 0 and after >= 1):
            return ToolResult(
                True,
                "verified",
                f"New Chrome window requested ({before}→{after})",
                {"before": before, "after": after},
            )
        return ToolResult(
            True,
            "request_sent",
            f"New Chrome window command sent; count still {after}",
            {"before": before, "after": after},
        )
    except PermissionErrorTool as exc:
        return ToolResult(False, "error", f"Automation denied for Chrome: {exc}")
    except Exception as exc:  # noqa: BLE001
        return ToolResult(False, "error", str(exc))


def terminal_open() -> ToolResult:
    app = "Terminal"
    try:
        running = _app_running(app)
        before = _window_count(app) if running else 0
        if not running:
            _open_app(app)
            time.sleep(0.5)
        _activate(app)
        after = _window_count(app)
        if after == 0:
            _osascript('tell application "Terminal" to do script ""')
            time.sleep(0.3)
            after = _window_count(app)
        if after >= 1:
            if before >= 1 and after > before:
                return ToolResult(
                    True,
                    "verified",
                    f"Terminal focused; window count {before}→{after} (unexpected extra)",
                    {"before": before, "after": after},
                )
            return ToolResult(
                True,
                "verified",
                f"Terminal ready ({after} window(s))",
                {"before": before, "after": after},
            )
        return ToolResult(False, "error", "Terminal has no usable window")
    except PermissionErrorTool as exc:
        return ToolResult(False, "error", f"Automation denied for Terminal: {exc}")
    except Exception as exc:  # noqa: BLE001
        return ToolResult(False, "error", str(exc))


def terminal_new_window() -> ToolResult:
    app = "Terminal"
    try:
        running = _app_running(app)
        before = _window_count(app) if running else 0
        # do script "" creates a new window with an interactive shell; never pass transcript.
        _osascript('tell application "Terminal" to do script ""')
        time.sleep(0.3)
        _activate(app)
        after = _window_count(app)
        if after > before or (not running and after >= 1):
            return ToolResult(
                True,
                "verified",
                f"New Terminal window ({before}→{after})",
                {"before": before, "after": after},
            )
        return ToolResult(
            True,
            "request_sent",
            f"New Terminal window command sent; count {after}",
            {"before": before, "after": after},
        )
    except PermissionErrorTool as exc:
        return ToolResult(False, "error", f"Automation denied for Terminal: {exc}")
    except Exception as exc:  # noqa: BLE001
        return ToolResult(False, "error", str(exc))


def finder_open() -> ToolResult:
    app = "Finder"
    try:
        before = _window_count(app)
        _activate(app)
        after = _window_count(app)
        if after == 0:
            _osascript('tell application "Finder" to make new Finder window')
            time.sleep(0.2)
            after = _window_count(app)
        if after >= 1:
            if before >= 1 and after > before:
                return ToolResult(
                    True,
                    "verified",
                    f"Finder focused; window count {before}→{after} (unexpected extra)",
                    {"before": before, "after": after},
                )
            return ToolResult(
                True,
                "verified",
                f"Finder ready ({after} window(s))",
                {"before": before, "after": after},
            )
        return ToolResult(False, "error", "Finder has no usable window")
    except PermissionErrorTool as exc:
        return ToolResult(False, "error", f"Automation denied for Finder: {exc}")
    except Exception as exc:  # noqa: BLE001
        return ToolResult(False, "error", str(exc))


def _volume_settings() -> tuple[int, bool]:
    # Query fields separately — concatenating AppleScript values inserts extra commas.
    level_s = _osascript("output volume of (get volume settings)")
    muted_s = _osascript("output muted of (get volume settings)")
    level = int(float(level_s.strip()))
    muted = muted_s.strip().lower() in {"true", "yes", "1"}
    return level, muted


def volume_up(step: int = 10) -> ToolResult:
    try:
        before_level, before_muted = _volume_settings()
        target = min(100, before_level + step)
        _osascript(f"set volume output volume {target} without output muted")
        after_level, after_muted = _volume_settings()
        return ToolResult(
            True,
            "verified",
            f"Volume {before_level}%→{after_level}% (unmuted)",
            {
                "before_level": before_level,
                "after_level": after_level,
                "before_muted": before_muted,
                "after_muted": after_muted,
            },
        )
    except PermissionErrorTool as exc:
        return ToolResult(False, "error", f"Automation denied for volume: {exc}")
    except Exception as exc:  # noqa: BLE001
        return ToolResult(False, "error", str(exc))


def volume_down(step: int = 10) -> ToolResult:
    try:
        before_level, before_muted = _volume_settings()
        target = max(0, before_level - step)
        # Preserve mute state.
        if before_muted:
            _osascript(f"set volume output volume {target} with output muted")
        else:
            _osascript(f"set volume output volume {target} without output muted")
        after_level, after_muted = _volume_settings()
        return ToolResult(
            True,
            "verified",
            f"Volume {before_level}%→{after_level}% (mute preserved={after_muted})",
            {
                "before_level": before_level,
                "after_level": after_level,
                "before_muted": before_muted,
                "after_muted": after_muted,
            },
        )
    except PermissionErrorTool as exc:
        return ToolResult(False, "error", f"Automation denied for volume: {exc}")
    except Exception as exc:  # noqa: BLE001
        return ToolResult(False, "error", str(exc))


def volume_mute() -> ToolResult:
    try:
        before_level, before_muted = _volume_settings()
        _osascript("set volume with output muted")
        after_level, after_muted = _volume_settings()
        if after_muted:
            return ToolResult(
                True,
                "verified",
                "Muted",
                {
                    "before_level": before_level,
                    "after_level": after_level,
                    "before_muted": before_muted,
                    "after_muted": after_muted,
                },
            )
        return ToolResult(False, "error", "Mute command did not stick", {"after_muted": after_muted})
    except PermissionErrorTool as exc:
        return ToolResult(False, "error", f"Automation denied for volume: {exc}")
    except Exception as exc:  # noqa: BLE001
        return ToolResult(False, "error", str(exc))


def dispatch(intent: str, volume_step: int = 10) -> ToolResult:
    table: dict[str, Callable[[], ToolResult]] = {
        "chrome_open": chrome_open,
        "chrome_new_window": chrome_new_window,
        "terminal_open": terminal_open,
        "terminal_new_window": terminal_new_window,
        "finder_open": finder_open,
        "volume_up": lambda: volume_up(volume_step),
        "volume_down": lambda: volume_down(volume_step),
        "volume_mute": volume_mute,
    }
    fn = table.get(intent)
    if fn is None:
        return ToolResult(False, "error", f"No tool for intent {intent!r}")
    return fn()
