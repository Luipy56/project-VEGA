"""Interaction ↔ Companion presentation helpers (pure logic + constants).

Operational mascot states stay independent. This module only covers window
presentation geometry, easing, and preference clamping.
"""

from __future__ import annotations

from typing import Any

# Visual targets (pt). Mascot canvas is 128 CSS-px; leave padding so scale does not clip.
COMPANION_WIDTH = 220
COMPANION_HEIGHT = 220
COMPANION_CORNER_RADIUS = 28
# ~130% of Interaction header mascot (130px → ~169px). Applied as explicit
# compact size in CSS — not a CSS transform (keeps geometric centering).
COMPANION_MASCOT_SCALE = 1.3

INTERACTION_MIN_SIZE = (420, 480)
COMPANION_MIN_SIZE = (180, 180)

TRANSITION_MS = 480
REDUCED_MOTION_MS = 120
CONTENT_FADE_MS = 160

MODE_INTERACTION = "interaction"
MODE_COMPANION = "companion"
MODE_COLLAPSING = "collapsing"
MODE_EXPANDING = "expanding"

PRESENTATION_MODES = frozenset(
    {MODE_INTERACTION, MODE_COMPANION, MODE_COLLAPSING, MODE_EXPANDING}
)
SETTLED_MODES = frozenset({MODE_INTERACTION, MODE_COMPANION})


def ease_out_cubic(t: float) -> float:
    """Ease-out cubic on [0, 1]."""
    t = 0.0 if t < 0 else 1.0 if t > 1 else float(t)
    u = 1.0 - t
    return 1.0 - u * u * u


def lerp(a: float, b: float, t: float) -> float:
    return float(a) + (float(b) - float(a)) * float(t)


def interpolate_frame(
    start: tuple[float, float, float, float],
    end: tuple[float, float, float, float],
    t: float,
    *,
    eased: bool = True,
) -> tuple[float, float, float, float]:
    """Interpolate (x, y, w, h). ``t`` is raw progress; optionally ease-out."""
    p = ease_out_cubic(t) if eased else (0.0 if t < 0 else 1.0 if t > 1 else float(t))
    return (
        lerp(start[0], end[0], p),
        lerp(start[1], end[1], p),
        lerp(start[2], end[2], p),
        lerp(start[3], end[3], p),
    )


def transition_duration_ms(reduced_motion: bool) -> int:
    return REDUCED_MOTION_MS if reduced_motion else TRANSITION_MS


def companion_frame_from_interaction(
    ix: float,
    iy: float,
    iw: float,
    ih: float,
    *,
    companion_w: float = COMPANION_WIDTH,
    companion_h: float = COMPANION_HEIGHT,
    saved_xy: tuple[float, float] | None = None,
) -> tuple[float, float, float, float]:
    """Target companion top-left frame with spatial continuity.

    Prefer a previously saved companion position when present; otherwise keep the
    interaction window's centre mapped onto the compact size.
    """
    cw = float(companion_w)
    ch = float(companion_h)
    if saved_xy is not None:
        return (float(saved_xy[0]), float(saved_xy[1]), cw, ch)
    cx = float(ix) + float(iw) / 2.0 - cw / 2.0
    cy = float(iy) + float(ih) / 2.0 - ch / 2.0
    return (cx, cy, cw, ch)


def clamp_topleft_frame(
    x: float,
    y: float,
    w: float,
    h: float,
    screens: list[tuple[float, float, float, float]],
    *,
    menu_bar: float = 24.0,
    dock_pad: float = 8.0,
) -> tuple[float, float, float, float]:
    """Clamp a top-left (x,y,w,h) frame into the visible union of screens.

    ``screens`` entries are Cocoa-style (origin_x, origin_y, width, height) with
    bottom-left origin. Conversion uses the primary screen height as pywebview does.
    """
    if not screens:
        return (float(x), float(y), float(w), float(h))

    # Primary screen = first entry (NSScreen.screens order).
    primary = screens[0]
    primary_h = float(primary[3])
    primary_origin_y = float(primary[1])

    # Convert top-left y into a cocoa bottom-left y for intersection tests.
    def to_cocoa(tx: float, ty: float, tw: float, th: float) -> tuple[float, float, float, float]:
        cocoa_y = primary_origin_y + primary_h - ty - th
        return (tx, cocoa_y, tw, th)

    def overlaps(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
        ax, ay, aw, ah = a
        bx, by, bw, bh = b
        return ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by

    tw = max(1.0, float(w))
    th = max(1.0, float(h))
    tx, ty = float(x), float(y)
    cocoa = to_cocoa(tx, ty, tw, th)

    # Pick the screen that contains the centre, else the closest.
    cx = cocoa[0] + tw / 2.0
    cy = cocoa[1] + th / 2.0
    best = screens[0]
    best_dist = float("inf")
    for scr in screens:
        sx, sy, sw, sh = (float(v) for v in scr)
        if sx <= cx <= sx + sw and sy <= cy <= sy + sh:
            best = scr
            best_dist = 0.0
            break
        dx = 0.0 if sx <= cx <= sx + sw else (sx - cx if cx < sx else cx - (sx + sw))
        dy = 0.0 if sy <= cy <= sy + sh else (sy - cy if cy < sy else cy - (sy + sh))
        dist = dx * dx + dy * dy
        if dist < best_dist:
            best_dist = dist
            best = scr

    sx, sy, sw, sh = (float(v) for v in best)
    # Visible work area: keep below menu bar, above dock pad.
    min_x = sx
    max_x = sx + sw - tw
    min_cocoa_y = sy + dock_pad
    max_cocoa_y = sy + sh - th - menu_bar
    if max_x < min_x:
        max_x = min_x
    if max_cocoa_y < min_cocoa_y:
        max_cocoa_y = min_cocoa_y

    cocoa_x = min(max(cocoa[0], min_x), max_x)
    cocoa_y = min(max(cocoa[1], min_cocoa_y), max_cocoa_y)
    # Back to top-left y in pywebview space.
    out_y = primary_origin_y + primary_h - cocoa_y - th
    _ = overlaps  # kept for clarity / future visible-union checks
    return (cocoa_x, out_y, tw, th)


def normalize_mode(value: Any, default: str = MODE_INTERACTION) -> str:
    raw = str(value or default).strip().lower()
    if raw in SETTLED_MODES:
        return raw
    if raw in PRESENTATION_MODES:
        # Mid-flight modes should not persist; fall back.
        return MODE_INTERACTION if raw == MODE_EXPANDING else MODE_COMPANION
    return default


def next_presentation_state(current: str, want_companion: bool) -> str:
    """Return the transition/settled state when requesting a mode change."""
    cur = str(current or MODE_INTERACTION).lower()
    if want_companion:
        if cur in {MODE_COMPANION, MODE_COLLAPSING}:
            return cur
        return MODE_COLLAPSING
    if cur in {MODE_INTERACTION, MODE_EXPANDING}:
        return cur
    return MODE_EXPANDING


def prefs_from_ui_mapping(ui: dict[str, Any] | None) -> dict[str, Any]:
    """Extract presentation prefs from config ``[ui]`` mapping."""
    raw = ui or {}
    mode = normalize_mode(raw.get("presentation_mode", MODE_INTERACTION))

    def _opt_float(key: str) -> float | None:
        if key not in raw or raw[key] is None:
            return None
        try:
            return float(raw[key])
        except (TypeError, ValueError):
            return None

    return {
        "mode": mode,
        "always_on_top": bool(raw.get("always_on_top", False)),
        "interaction_width": int(raw.get("window_width", 480) or 480),
        "interaction_height": int(raw.get("window_height", 620) or 620),
        "interaction_x": _opt_float("interaction_x"),
        "interaction_y": _opt_float("interaction_y"),
        "companion_x": _opt_float("companion_x"),
        "companion_y": _opt_float("companion_y"),
        "companion_width": COMPANION_WIDTH,
        "companion_height": COMPANION_HEIGHT,
        "companion_mascot_scale": COMPANION_MASCOT_SCALE,
        "transition_ms": TRANSITION_MS,
        "reduced_motion_ms": REDUCED_MOTION_MS,
        "corner_radius": COMPANION_CORNER_RADIUS,
    }
