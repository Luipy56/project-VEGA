# Companion presentation mode

VEGA keeps a single native pywebview/`NSWindow` and morphs between two **presentation** modes. Operational mascot states (Idle / Listening / Thinking / Speaking / …) stay independent.

| Mode | Window | Content |
|------|--------|---------|
| **Interaction** | Full liquid-glass UI (~480×620) | Header, composer, toolbar, response, settings |
| **Companion** | Compact ~128×128 pt, rounded | Mascot only (~130% scale), centred |

## Controls

| Action | How |
|--------|-----|
| Collapse | Header **Companion** button (tooltip `Switch to Companion Mode`) or ⌘⇧C |
| Expand | Double-click mascot, Escape, ⌘⇧E, or context menu **Expand VEGA** |
| Drag | Drag companion background / mascot (does not expand) |
| Always on Top | Companion context menu (optional; default off; persisted) |
| Settings | Context menu expands then opens Settings |
| Quit | Context menu **Quit VEGA** |

## Transition

State machine: `INTERACTION → COLLAPSING → COMPANION → EXPANDING → INTERACTION`.

- Native frame via AppKit `NSAnimationContext` / `animator().setFrame` (~480 ms ease-out; ~120 ms when Reduced Motion).
- JS drives `data-presentation` on `<body>` for chrome fade + mascot scale in parallel.
- Mid-flight reverse restarts from the **current** window geometry (no snap).
- Same mascot canvas instance — no remount, no animation clock reset.

## Persistence (`config.toml` `[ui]`)

| Key | Role |
|-----|------|
| `presentation_mode` | `interaction` \| `companion` |
| `always_on_top` | Companion float preference |
| `window_width` / `window_height` | Last Interaction size |
| `interaction_x` / `interaction_y` | Last Interaction top-left |
| `companion_x` / `companion_y` | Last Companion top-left |

Frames are clamped to visible displays (menu bar / Dock pad).

## Implementation map

| Piece | Path |
|-------|------|
| Geometry / easing / prefs | `ui_presentation.py` |
| Native bridge + JS API | `ui.py` (`VegaApi`) |
| DOM / gestures / keys | `ui_assets/app.js` |
| Chrome hide + scale | `ui_assets/styles.css` |
| Collapse control | `ui_assets/index.html` `#companion-btn` |
| Config patch | `context/config_io.py` `update_ui_toml` (repairs glued/duplicate `[ui]` before write) |

## Out of scope (this FEAT)

Full developer animation laboratory / slow-mo tuning panel — follow-up.

## Related

- Operator brief: [`companion-mode-brief.md`](companion-mode-brief.md)
- Mascot architecture: [`mascot.md`](mascot.md)
