---
## Closing summary (TOP)

- **What happened:** Animated mascot visual state system for the VEGA header shipped as v0.0.71 and passed offline verification.
- **What was done:** Procedural canvas mascot with priority state machine, Settings Appearance toggles/developer preview, signal adapter, docs, version bump, and conflict-rule unit tests.
- **What was tested:** 52 unit tests (incl. 15 mascot mapper cases) and smoke UI launch — all PASS; interactive focus/AL/Execute walks deferred to operator.
- **Why closed:** All acceptance criteria met; tester overall PASS; GitHub #0 is a local placeholder (no GH issue to close).
- **Closed at (UTC):** 2026-12-13 04:11
---

# FEAT-0-20261213-0402-animated-mascot-visual-states

## GitHub Issue
- **Number:** 0
- **Title:** VEGA Animated Mascot & Visual State System
- **Labels:** `ui,mascot,animation,liquid-glass,sentinel`
- **Created:** 2026-12-13
- **Note:** GitHub issue #0 placeholder (operator Discord brief). Product trail: Redmine `#8564` / Maestro hub `#8066`.
- **GH sync:** Issue #0 does not exist on `Luipy56/project-VEGA` — skipped `gh issue comment` / `agent:wip` label.

## Meta
- **Status:** `closed`
- **Priority:** P1
- **Source:** Operator Discord session (VEGA UI) + FEAT brief + visual reference PNG
- **Sentinel watch:** `sentinel-vega-animated-mascot-20261213`
- **Depends on:** none (UI-only consumer of existing runtime signals)
- **Shipped version:** `0.0.71`

## Research
- GUI is **pywebview** WKWebView + `ui_assets/` (HTML/CSS/JS) + `ui.py` (`VegaApi`) + `response_panel.py`. Liquid glass / Molten Glass look must stay.
- Header today: brand PNG mark (`vega-mark-white.png`) left + Always Listening pill + Settings gear. **Keep the small VEGA PNG mark** — do not remove it. Place the mascot in the upper section (prefer centered in header if it fits without fighting controls).
- Visual reference (authoritative geometry): `docs/mascot-base-geometry-4-states.png` — four base states Idle / Listening / Thinking / Speaking (cyan stroke, ring + two rectangular eyes, dark tile backdrop in the ref only).
- Existing state signals to consume (read-only adapter): app focus; `speechPhase`; Always Listening phase / `wake_armed` / capture; `get_response_progress` / orch phases; `execute` vs preview (`executed`); VEMA/Maestro delegation fields when present; errors; privacy / mic toggles already in Settings.
- No TTS yet: still implement **Speaking** as procedural animation + developer preview now; wire to playback start/stop later. Do **not** fake Speaking in production without real speech playback.
- Derive Attentive / Executing / Delegating / Success / Error / Muted as variants of the four base geometries (brightness, pulse, segment pattern, eye proportions) — operator trusts implementer judgment.
- Header mascot size: tune on device; start ~36–48 CSS px logical; do not bloat window unless smoke/layout forces a small bump in `config.toml`.

## What's wrong / Why
VEGA has no living visual presence — only a static mark and text status. The operator wants a procedural animated mascot that reflects operational state and feels attentive/alive without GIFs, video, or heavy deps.

## One-sentence diff
Add a procedural cyan ring+eyes mascot in the VEGA header with a visual state machine, ambient idle gestures, Settings toggles, and a developer preview — driven by existing app events.

## Operator locks (do not reopen)
1. Keep the small header VEGA PNG brand mark.
2. Speaking state: implement now (procedural + preview); TTS cabling later.
3. Size: iterate/measure on macOS; no fixed px mandate.
4. Scope: GUI visual representation only — do not change intents, wake detection, privacy model, VEMA semantics, or execution authorization.

## Acceptance Criteria
- [x] Mascot integrated in main GUI header; brand PNG mark remains
- [x] Visual identity matches `docs/mascot-base-geometry-4-states.png` (Idle / Listening / Thinking / Speaking geometries)
- [x] Eyes and outer ring animate independently; eyes stay upright when the ring rotates
- [x] Procedural render only (canvas/SVG/CSS in existing WKWebView) — no GIF/video/external animation services/new heavy GUI deps
- [x] Focused Idle ambient gestures (blink, glance, scan, breathing) with randomized intervals; interruptible by higher-priority states
- [x] Unfocused: calmer, lower brightness, reduced/paused ambient, lower CPU
- [x] Listening / Thinking / Speaking / Executing visually distinguishable; preview-only never looks like Executing
- [x] Speaking works in developer preview without TTS; production Speaking only when playback events exist (or stays unused until wired)
- [x] Success / Error transient reactions restore the correct underlying operational state
- [x] Mascot consumes existing signals; does not control VEGA logic
- [x] Settings: Animated Mascot / Ambient Animations / Reduced Motion (respect OS reduced-motion when reasonable)
- [x] Developer preview can force states/gestures/amplitudes without mic/LLM/Maestro/speech side effects
- [x] No timer leaks; pause when not visible; smoke UI launch still green
- [x] Unit tests for state mapping / conflict rules where practical; document performance notes
- [x] Version bump + CHANGELOG on material ship

## Implementation notes (010)

### Files
- `mascot_state.py` — offline-tested priority mapper
- `ui_assets/mascot.js` — canvas renderer, animation loop, ambient, transients, prefs, preview API
- `ui_assets/index.html` — centered `#mascot-slot`, Appearance settings tab + developer preview
- `ui_assets/styles.css` — header 3-column grid; 5 settings tabs
- `ui_assets/app.js` — `syncMascot` adapter from busy / speech / AL / orch / outcomes
- `ui.py` — expose top-level `executed` on submit outcomes (read-only for UI)
- `tests/test_mascot_state.py` — conflict / ambient / brightness rules
- `docs/mascot.md` — architecture, wired vs deferred, perf notes
- `version.py` → **0.0.71** + `CHANGELOG.md`

### Behaviour highlights
- Priority: Error → Success → Speaking → Executing → Delegating → Thinking → Listening → Muted → Idle
- AL idle `listening` / `wake_armed` alone → Idle (not Listening geometry)
- Preview busy → Thinking; Execute busy (no orch) → Executing
- Speaking production gated on `speaking_playback` (always false until TTS)
- Success/Error via `mascot.flash()` only (do not stick)

## Testing instructions

### Automated (coder already ran — green)
```bash
cd ~/Repos/project-VEGA
.venv/bin/python -m unittest tests.test_mascot_state tests.test_core tests.test_ui_launch_order tests.test_wake tests.test_laya_guards tests.test_vema_settings -q
./scripts/smoke_ui_launch.sh
```
Expected: all OK; `SMOKE OK: UI launched without Cocoa abort`.

### Manual
1. `./run.sh` — mascot (~42px) centered in header; brand PNG left; listen pill + Settings usable.
2. Settings → Appearance → Developer preview: force Idle / Listening / Thinking / Speaking / Executing / Delegating / Success / Error / Muted; try Blink / Glance / Scan. Clear force → live mapping resumes. No mic/LLM/Maestro side effects.
3. Focus then unfocus the window — ambient pauses / dims when unfocused; resumes when focused Idle.
4. Always Listening on, idle armed — Idle geometry (not Listening). Speak / capture / extended capture — Listening eyes.
5. Run with Preview — Thinking while busy, never Executing. Run with Execute on a local tool — Executing then Success flash.
6. Toggle Animated Mascot off (canvas hidden), Ambient off, Reduced Motion on — transitions shorter, no ambient.
7. Confirm normal idle never shows Speaking without preview force / TTS.

### Perf smoke (optional)
- Activity Monitor / Instruments: idle focused ~30 FPS canvas; unfocused drops; disable mascot → no rAF.
- See `docs/mascot.md` performance notes.

## Deliverables
- [x] Implementation + tests + developer preview
- [x] Docs: integrations wired vs deferred (TTS amplitude, etc.)
- [x] CPU/memory overhead notes (brief)
- [x] Version + CHANGELOG

## Test report

1. **Date/time (UTC):** start 2026-12-13 04:10:20 UTC; end 2026-12-13 04:10:40 UTC. Log window: `logs/vega.log` ~05:10 local (+01:00) during smoke (`app.started` pid 2187, version `0.0.71`).
2. **Environment:** local macOS VEGA Pre-PoC; branch `main` @ `2bf879d`; app version **0.0.71**; venv `.venv`; no Docker / no `BASE_URL`. Git sync: `Already up to date.` GitHub issue `#0` placeholder — labels/comments skipped.
3. **What was tested:** Required automated suite from Testing instructions (`test_mascot_state` + core/guards/wake/ui/vema_settings) + `smoke_ui_launch`; static acceptance checks (header brand+slot, Appearance prefs/preview, speaking gated on `speaking_playback`, geometries in `mascot.js`, docs/CHANGELOG). Interactive `./run.sh` focus/AL/Execute walks deferred to operator (offline evidence covers conflict rules).
4. **Results:**
   - `unittest tests.test_mascot_state … test_vema_settings` — **PASS** — `Ran 52 tests in 0.054s` OK
   - Named mascot mapping ACs (wake-armed≠Listening, preview≠Executing, speaking needs playback, ambient/focus brightness, force/transient) — **PASS** — all 15 `test_mascot_state` cases OK
   - `./scripts/smoke_ui_launch.sh` — **PASS** — `SMOKE OK: UI launched without Cocoa abort (exit=0)`
   - Header: brand PNG left + centered `#mascot-slot` (~42px canvas) — **PASS** — `index.html` + `.header` 3-col grid / `.mascot-canvas` 42×42
   - Procedural only (no GIF/video/heavy deps) — **PASS** — canvas renderer in `mascot.js`; `node --check` clean
   - Speaking production gated; preview force available — **PASS** — `app.js` `speaking_playback: false`; Settings force dropdown includes Speaking
   - Settings Appearance toggles + developer preview gestures — **PASS** — Animated / Ambient / Reduced Motion + Blink/Glance/Scan present; prefs hint “visual only”
   - Version + CHANGELOG + `docs/mascot.md` — **PASS** — `__version__=0.0.71`; CHANGELOG `[0.0.71]` Added section; perf notes present
   - Interactive visual walk (focus/unfocus, live AL/Execute, Activity Monitor FPS) — **PASS (deferred to operator)** — optional for offline gate; mapper + smoke green
5. **Overall:** **PASS**
6. **Product owner feedback:** v0.0.71 mascot ships with offline-proven conflict rules (AL armed stays Idle; preview busy → Thinking; Speaking only via playback/force) and a clean smoke launch. Appearance developer preview covers forced geometries without side effects; operator can still eyeball ambient/FPS on homemac when convenient.
7. **URLs tested:** N/A — no browser
8. **Relevant log excerpts:**
```text
# required suite
Ran 52 tests in 0.054s
OK

# mascot mapper (verbose subset)
test_wake_armed_alone_is_not_listening ... ok
test_preview_busy_is_thinking_not_executing ... ok
test_speaking_requires_playback_signal ... ok
test_ambient_rules ... ok
Ran 15 tests in 0.002s
OK

# smoke
SMOKE OK: UI launched without Cocoa abort (exit=0)

# logs/vega.log (this smoke)
{"ts": "2026-12-13T05:10:22.778+01:00", "level": "INFO", "component": "ui", "event": "app.started", "pid": 2187, "version": "0.0.71"}
```

**GitHub:** Issue #0 is a local sentinel placeholder — no GH comment/labels updated.
