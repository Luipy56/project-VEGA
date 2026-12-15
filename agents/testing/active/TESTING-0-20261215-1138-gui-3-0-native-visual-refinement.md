# FEAT: VEGA GUI 3.0 — Native Visual Refinement

**Priority:** P0 Companion defects, then P1 Liquid Minimal + mascot finish
**Baseline:** current HEAD (~0.0.102+)
**Spec:** `docs/gui-3.0/MAESTRO-PROMPT.md`
**Refs:** `docs/gui-3.0/mockups/`, `docs/gui-3.0/reference/`, `docs/gui-3.0/tokens.css`, `docs/gui-3.0/palette.json`

## Goal

Polish Aqua GUI to Liquid Minimal (professional macOS app). Fix Companion centering, residual chrome, native dragging first. Preserve morph, ops, STT/TTS/LLM/Maestro semantics.

## Root causes (Phase A — confirmed)

1. **Residual control:** `#companion-expand-btn` is forced `display: inline-flex` in companion/collapsing — matches upper-right fragment in v0.0.112 shots. Spec: settled companion = mascot only; restore via tap / Esc / context menu / ⌘⇧E.
2. **Centering:** Compact layout still inherits interaction header geometry; scaled mascot (176 CSS + 1.2 transform + 128 canvas) not a dedicated compact slot accounting for FullSizeContentView insets.
3. **Drag:** Mascot uses `-webkit-app-region: no-drag` and fills the surface; JS only tracks pointer delta for tap-vs-drag and never moves the window. Need `setMovableByWindowBackground_(True)` + drag region on compact surface; keep tap/dblclick/context menu.

## Phase A checklist

- [x] Hide/remove expand button from settled companion (and collapsing); keep accessible restore paths
- [x] Dedicated compact presentation layout; center circular geometry ±1pt
- [x] Native drag from background + mascot; drag ≠ expand; persist position
- [x] Preserve animated resize both ways + Reduced Motion (unchanged morph path)
- [ ] Aqua verify + screenshots/recordings → `docs/gui-3.0/validation/` + Maestro outbound

## Phase B checklist (Interaction Liquid Minimal)

- [x] Tokens from palette; remove redundant brand mark; toolbar Companion+Settings
- [x] Composer + integrated Run; control row; response hierarchy; Details collapsed
- [x] Settings same tokens; no backend refactors

## Phase C checklist

- [x] Substantially reduce permanent Idle glow; keep Organic Motion / eyes / ring / Speaking

## Out of scope

Unrelated backend; heavy deps; mascot redesign; framework replacement.

## Implementation summary (coder 2026-12-15)

**Phase A (prior + this tree):** expand btn never shown; compact mascot size via `--companion-mascot-size` (no CSS scale); `begin_companion_window_drag` / AppKit drag; title chip suppressed in companion.

**Phase B (v0.0.114):** Interaction Liquid Minimal layout:
- Removed inner brand mark; restrained `VEGA` title + upper-right Companion/Settings icons
- Hero column: centered mascot + visible Ready row (`status-dot` / `status-label`)
- Composer: integrated Run arrow (`#run-btn.run-arrow`); Always Listening + Preview/Execute control row; Cancel stays when busy
- Replaced dual bordered Last Action / Response cards with primary Response + quiet last-action summary; footer version beside Details
- Settings popover uses Liquid Minimal surface/border tokens

**Phase C:** Idle ring glow forced off (`glowBlur = 0` unless operational state).

GitHub issue **#0** absent — skipped `gh issue comment` / `agent:wip` label. Product trail Redmine `#8564`.

## Testing instructions

### Automated (required)

```bash
cd ~/Repos/project-VEGA
.venv/bin/python -m unittest tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order tests.test_ui_presentation tests.test_mascot_gaze -q
./scripts/smoke_ui_launch.sh
```

Expect: all tests OK; `SMOKE OK` (no Cocoa abort).

### Manual Aqua (required for visual acceptance)

1. `./run.sh` on homemac (real Aqua session — not SSH-only / browser-only).
2. **Interaction:** Confirm no brand mark; title + Companion/Settings top-right; mascot centered with Ready; composer Run arrow submits (Enter still works); Always Listening + Preview/Execute; Response hierarchy (idle: “How can I help you?” / waiting line); Details collapsed; version footer.
3. **Companion:** Collapse → mascot only (no residual button/title); drag from background and mascot; tap / Esc / ⌘⇧E / context menu restore; rapid reverse morph; Reduced Motion short path.
4. **Ops:** Preview vs Execute, busy/cancel, Always Listening on/off indicator honesty, Settings open/close, Listening/Thinking/Speaking mascot (Idle clean geometry, no permanent glow).
5. Capture before/after screenshots + short recordings → `docs/gui-3.0/validation/` when operator can; note any mockup deviations.

### Coder self-check (already run)

- Unit suite above: **OK** (46 tests)
- `smoke_ui_launch.sh`: **SMOKE OK**
- Version bumped to **0.0.114**
