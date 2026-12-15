# FEAT: VEGA GUI 3.0 — Native Visual Refinement

**Priority:** P0 Companion defects, then P1 Liquid Minimal + mascot finish
**Baseline:** current HEAD (**0.0.115**)
**Spec:** `docs/gui-3.0/MAESTRO-PROMPT.md`
**Refs:** `docs/gui-3.0/mockups/`, `docs/gui-3.0/reference/`, `docs/gui-3.0/tokens.css`, `docs/gui-3.0/palette.json`

## Goal

Polish Aqua GUI to Liquid Minimal (professional macOS app). Fix Companion centering, residual chrome, native dragging first. Preserve morph, ops, STT/TTS/LLM/Maestro semantics.

## Root causes (Phase A — confirmed)

1. **Residual control:** `#companion-expand-btn` is forced `display: none` + `hidden` / `aria-hidden` / `tabindex=-1`. Spec: settled companion = mascot only; restore via tap / Esc / context menu / ⌘⇧E.
2. **Centering:** Dedicated compact slot via `--companion-mascot-size` (no CSS scale); companion ambient wash disabled so it does not fake a title strip.
3. **Drag:** `begin_companion_window_drag` + `setMovableByWindowBackground_(True)`; mascot stays `no-drag` for tap/dblclick/context menu.

## Phase A checklist

- [x] Hide/remove expand button from settled companion (and collapsing); keep accessible restore paths
- [x] Dedicated compact presentation layout; center circular geometry ±1pt
- [x] Native drag from background + mascot; drag ≠ expand; persist position
- [x] Preserve animated resize both ways + Reduced Motion (unchanged morph path)
- [x] Opaque Aqua validation shots → `docs/gui-3.0/validation/` (Interaction / Companion / Settings). Interactive Manual Aqua (drag/morph/Reduced Motion) still required for tester PASS.

## Phase B checklist (Interaction Liquid Minimal)

- [x] Tokens from palette; remove redundant brand mark; toolbar Companion+Settings
- [x] Composer + integrated Run; control row; response hierarchy; Details collapsed
- [x] Settings same tokens; no backend refactors
- [x] v0.0.115 polish: centered title, quiet single-surface composer, circular Run, denser Settings material

## Phase C checklist

- [x] Substantially reduce permanent Idle glow; keep Organic Motion / eyes / ring / Speaking

## Out of scope

Unrelated backend; heavy deps; mascot redesign; framework replacement.

## Implementation summary (coder 2026-12-15)

**Prior (≤0.0.114):** Phase A/B/C code landed; tester returned WIP because Manual Aqua + real validation artifacts were missing (`after-desktop.png` was wallpaper-only).

**This pass (0.0.115):**
- Liquid Minimal Interaction polish vs mockup `01-interaction-mode`: centered restrained `VEGA` title; quiet composer (no stacked glass / double border); circular `#run-btn`; Settings solid surface token.
- Expand control hard-hidden from a11y (`hidden` + `aria-hidden` + `tabindex=-1` + CSS).
- Companion: kill ambient `::before` wash / shell fill with `--vega-bg` so compact face has no title-band illusion.
- Opaque capture harness `scripts/gui30_validation_shots.py` → `docs/gui-3.0/validation/{interaction-idle,companion,settings}.png` + README. Settled companion grab waits for `data-presentation=companion`.
- Pixel probe on companion shot: cyan bbox centre ≈ window centre (gap-weighted mean is left-biased by design). No residual grey control in top-right (only y=0 edge AA).

**Mockup deviations (honest):** native title bar still shows `VEGA v0.0.115` in Interaction (mockup centers a soft in-content title only); live vibrancy path may read softer than opaque validation shots; no recordings of morph/drag yet (tester/operator).

GitHub issue **#0** absent — skipped `gh issue comment` / `agent:wip` label. Product trail Redmine `#8564`.

## Testing instructions

### Automated (required)

```bash
cd ~/Repos/project-VEGA
.venv/bin/python -m unittest tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order tests.test_ui_presentation tests.test_mascot_gaze -q
./scripts/smoke_ui_launch.sh
```

Expect: all tests OK; `SMOKE OK` (no Cocoa abort).

Optional re-capture (opaque harness; overwrites validation PNGs):

```bash
.venv/bin/python scripts/gui30_validation_shots.py
ls docs/gui-3.0/validation/
```

### Manual Aqua (required for visual acceptance)

1. `./run.sh` on homemac (real Aqua session — not SSH-only / browser-only). Prefer vibrancy build (default), not the opaque harness.
2. **Interaction:** Centered title (no brand PNG); Companion/Settings top-right; mascot + Ready; quiet composer + circular Run (Enter still works); Always Listening + Preview/Execute; Response hierarchy idle copy; Details collapsed; version footer.
3. **Companion:** Collapse → mascot only (no residual button/title strip); drag from background and mascot; tap / Esc / ⌘⇧E / context menu restore; rapid reverse morph; Reduced Motion short path.
4. **Ops:** Preview vs Execute, busy/cancel, Always Listening honesty, Settings open/close, Listening/Thinking/Speaking mascot (Idle clean geometry, no permanent glow).
5. Confirm `docs/gui-3.0/validation/` shots match live chrome; add short morph/drag recordings if practical.

### Coder self-check (already run)

- Unit suite above: **OK** (46 tests)
- `smoke_ui_launch.sh`: **SMOKE OK**
- Validation shots written: `interaction-idle.png`, `companion.png`, `settings.png`
- Version **0.0.115**

## Test report

_(tester fills)_
