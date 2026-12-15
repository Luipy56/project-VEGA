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

## Test report

1. **Date/time (UTC):** 2026-12-15 13:17:02 – 13:17:48 UTC. Log window: `logs/2026-12-15/ui.jsonl` (smoke/`app.started` for v0.0.114).
2. **Environment:** Local macOS (homemac/darwin), branch `main`, venv `.venv`, version **0.0.114**. No Docker/compose. `BASE_URL` N/A (pywebview app). No production deploy.
3. **What was tested:** Required automated suite from Testing instructions; static skim of Liquid Minimal / Companion wiring; attempted visual evidence under `docs/gui-3.0/validation/`. Interactive Manual Aqua (Interaction/Companion/Ops) not completed in this agent session.
4. **Results:**
   - Unit tests (`test_core`, `test_laya_guards`, `test_wake`, `test_ui_launch_order`, `test_ui_presentation`, `test_mascot_gaze`): **PASS** — `Ran 46 tests in 0.187s` / `OK`.
   - `./scripts/smoke_ui_launch.sh`: **PASS** — `SMOKE OK: UI launched without Cocoa abort (exit=0)`; `ui.jsonl` shows `app.started` version `0.0.114` at 14:17 local.
   - Static wiring (expand hidden, `--companion-mascot-size`, `begin_companion_window_drag` / `setMovableByWindowBackground_(True)`, Idle `glowBlur=0`, `run-arrow` / Ready row / no brand PNG): **PASS** — confirmed in `styles.css` / `app.js` / `ui.py` / `mascot.js` / `index.html` (supports coder claims; not a substitute for Aqua).
   - Manual Aqua Interaction layout (no brand mark, title+icons, composer Run, Response hierarchy, Details collapsed): **FAIL** — not interactively verified; no Interaction screenshot in `docs/gui-3.0/validation/`.
   - Manual Aqua Companion (mascot-only, native drag, tap/Esc/⌘⇧E restore, morph, Reduced Motion): **FAIL** — not interactively verified this run.
   - Manual Aqua Ops (Preview/Execute, busy/cancel, Always Listening honesty, Settings, Idle vs operational glow): **FAIL** — not interactively verified this run.
   - Validation artifacts / Maestro outbound: **FAIL** — only `docs/gui-3.0/validation/after-desktop.png` present; shows desktop wallpaper + Python menu bar, not VEGA Interaction/Companion chrome. Phase A “Aqua verify + screenshots” remains unchecked.
5. **Overall:** **FAIL** — automated required checks pass; Manual Aqua (required for visual acceptance) incomplete.
6. **Product owner feedback:** Ship-blocking for visual acceptance is still the live Aqua pass on homemac (collapse/expand, drag≠expand, Idle geometry). Automated gate is green at 0.0.114, so the remaining work is operator visual sign-off plus real Interaction/Companion captures into `docs/gui-3.0/validation/`, not more unit churn. After Aqua PASS, coder can flip this WIP → UNTESTED for a retest.
7. **URLs tested:** N/A — no browser.
8. **Relevant log excerpts:**
```text
# unittest
Ran 46 tests in 0.187s
OK

# smoke
SMOKE OK: UI launched without Cocoa abort (exit=0)

# logs/2026-12-15/ui.jsonl
{"ts": "2026-12-15T14:17:02.917+01:00", "level": "INFO", "component": "ui", "event": "app.started", "pid": 24301, "run_id": "188e95242bc7", "version": "0.0.114"}
```

GitHub issue **#0** absent — skipped `gh issue comment` / label updates.
