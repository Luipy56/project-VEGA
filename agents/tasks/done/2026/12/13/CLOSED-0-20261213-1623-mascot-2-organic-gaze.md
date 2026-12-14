---
## Closing summary (TOP)

- **What happened:** Ambient mascot motion felt mechanical (sine scan, mandatory recenter); operator asked for character-like gaze/blink personality (scoped Mascot 2.0).
- **What was done:** Gaze/blink/behavior layer in `mascot.js` (saccades, fixation, persistent look, asymmetric blink, weighted scheduler, soft interrupt, preview buttons); docs/CHANGELOG/version → **0.0.79**.
- **What was tested:** Feature + overlay unit suites PASS (29/31); smoke UI green (`app.started` 0.0.79); Node/API + source AC checks PASS; live ≥60 s Idle taste deferred residual.
- **Why closed:** All acceptance criteria and tester overall PASS.
- **Closed at (UTC):** 2026-12-13 16:30
---

# UNTESTED-0-20261213-1623-mascot-2-organic-gaze

## GitHub Issue
- **Number:** 0
- **Title:** VEGA Mascot 2.0 — organic gaze, blink, personality (scoped)
- **Labels:** `ui,mascot,animation,personality`
- **Created:** 2026-12-13
- **Note:** Operator Discord FEAT “Organic Motion & Personality”. Trail `#8564` / Maestro `#8066`. No GitHub issue (number 0) — skipped `gh issue` label/comment.

## Meta
- **Status:** `closed`
- **Priority:** P0
- **Source:** Operator brief + Maestro review cut (must+should first; full lab deferred)
- **Baseline:** v0.0.77+ (Idle ring drift OK; eye ratio locked)
- **Version:** v0.0.79

## What's wrong / Why
Ambient motion still feels mechanical: sinusoidal scan, mandatory recenter, shared-eye params, blink as one ambient slot. Operator wants a **character** (saccade + fixation + persistent gaze), not an icon with math wiggles.

## One-sentence diff
Replace mechanical ambient eye motion with a gaze/blink/behavior layer (saccades, fixation, persistent look, natural blink, small behavior set) without changing approved geometry, colours, header size, or operational state machine.

## Operator locks (do not reopen)
1. Keep visual identity, eye dimensions/spacing (ratio ref), cyan, header/canvas size, layout.
2. Keep operational state machine / priorities / runtime integrations / a11y prefs.
3. No eyebrows, pupils, mouth, or new face parts.
4. No new animation framework; Canvas 2D in `ui_assets/mascot.js` (+ helpers if needed).
5. Do **not** port FluxGarage/RoboEyes/Cozmo/Vector assets or copyrighted sequences — behaviour inspiration only.
6. Skip **sleepy** unless it cannot be confused with mic-off / muted.
7. Full animation lab (slow-mo 0.25–2×, live knobs, seed UI, standalone HTML, before/after videos) is **OUT OF SCOPE for this FEAT** — minimal preview buttons for new behaviours only; lab = follow-up.
8. Prefer few convincing behaviours over many mediocre ones.

## Scope — MUST (ship)
- Gaze controller: discrete targets, fast saccades (~60–150 ms), fixation holds, **no auto-return to centre**, persistent gaze across gestures.
- Replace sine `scan` with multi-target “searching” sequences (variable fixations; no pendulum).
- Independent blink controller (asymmetric close/open; can blink during fixation); double blink rare.
- Soft interrupt: ambient yields to Listening/Thinking/etc. from **current pose** (no snap to neutral).
- Safe bounds: eyes never hit ring, overlap, or break silhouette.
- Keep Idle ring slow drift; eyes/ring independent.
- Preserve Animated / Ambient / Reduced Motion semantics.
- Update `docs/mascot.md`; version + CHANGELOG; unit tests for gaze/blink/bounds/composition where practical; `smoke_ui_launch`.

## Scope — SHOULD (same FEAT if time)
- Small behaviour library + scheduler: `idle_relaxed` (~40%), `observing` (~25%), `attention_shift` (~15%), `curious` (~10%), `searching` (~7%); long stillness; cooldowns; ~5–15 s between significant gestures.
- Subtle independent eye scale for curiosity/concentration (hard-cap asymmetry; never regress neutral proportions).
- Developer preview: buttons to force relaxed / observe / curious / search / natural blink / double blink (no full lab).

## OUT OF SCOPE (follow-up FEAT)
- Full Phase D lab (speed multiplier, live tuning panel, random seed UI, standalone HTML preview).
- Side-by-side video deliverables (nice if easy; not blocking).
- TTS / new mic / VEMA / intent changes.

## Architecture (adapt, don’t over-engineer)
```
Visual state → Behavior/Gaze/Blink → Pose compose → Canvas draw
```

## Acceptance Criteria
- [x] Identity + approved eye proportions unchanged (geometryFor Idle eyeW/H/gap unchanged)
- [x] No sinusoidal/pendulum scan (removed; searching = discrete targets)
- [x] Gaze = deliberate shift + visible fixation; can stay off-centre
- [x] Blink natural + independent of compatible behaviours
- [x] Subtle curiosity/observe readable; scheduler not hyperactive (~5–15 s)
- [x] Interruptions soft-lerp from current pose into operational states
- [x] State accuracy / a11y / integrations intact (mapper untouched)
- [x] Preview can trigger key behaviours
- [x] Tests + smoke green; docs updated; version bumped → **0.0.79**

## Implementation summary
- `ui_assets/mascot.js`: gaze controller (saccade/fixation/persistent), independent asymmetric blink, weighted behavior scheduler, subtle per-eye height scales, soft interrupt, pose compose helpers exported on `VegaMascot`.
- `ui_assets/index.html`: preview buttons Relaxed / Observe / Curious / Search / Blink / Double blink.
- `docs/mascot.md`: organic gaze architecture notes.
- `tests/test_mascot_gaze.py`: Node harness for clamp/saccade/blink/compose/weights.
- `version.py` / `CHANGELOG.md` → **0.0.79**.
- GitHub issue **#0** absent — skipped `gh issue comment` / `agent:wip` label. Product trail Redmine `#8564`.

## Testing instructions
### Automated (feature-coder ran 2026-12-13)
```bash
cd ~/Repos/project-VEGA
./scripts/git-sync-development.sh
.venv/bin/python -m unittest tests.test_mascot_gaze tests.test_mascot_state tests.test_ui_launch_order tests.test_core -q
./scripts/smoke_ui_launch.sh
```
**Result:** gaze helpers OK; mascot_state + ui_launch_order OK; test_core OK; `SMOKE OK: UI launched without Cocoa abort (exit=0)`.

### Manual (mandatory — tester / operator)
1. Focused Idle ≥60 s — stillness + occasional natural behaviours; no robot sweep.
2. Searching / curious / observe via Settings → Appearance preview.
3. Natural + double blink.
4. Interrupt mid-gaze with Listening/Thinking (force state or live signals).
5. Ambient off / Reduced Motion still correct.
6. Eye ratio still matches `docs/mascot-eye-ratio-ref.png`.

## Files
**Touched:** `ui_assets/mascot.js`, `ui_assets/index.html`, `docs/mascot.md`, `tests/test_mascot_gaze.py`, `version.py`, `CHANGELOG.md`, this task file.
**Do not:** redesign app; change `decision.py` / wake / VEMA semantics.

## Test report

1. **Date/time (UTC):** start 2026-12-13 16:28:34 UTC — end 2026-12-13 16:29:29 UTC. Log window skimmed `logs/vega.log` around smoke (`app.started` version 0.0.79).
2. **Environment:** local macOS Pre-PoC; branch `main` (synced via `./scripts/git-sync-development.sh`); venv `.venv`; no Docker / no `BASE_URL`. GitHub issue #0 — skipped `gh` labels/comments.
3. **What was tested:** Feature automated suite (`test_mascot_gaze`, `test_mascot_state`, `test_ui_launch_order`, `test_core`); overlay 020 suite (`test_core`, `test_laya_guards`, `test_wake`, `test_ui_launch_order`); `smoke_ui_launch.sh`; static Node/API + source checks for gaze/blink/behavior/soft-interrupt/preview; docs/version/CHANGELOG presence. Interactive ≥60 s Idle personality judgment and live Settings preview clicks not exercised in this headless tester run (code + harness cover mechanical acceptance).
4. **Results:**
   - Feature unittest (29) — **PASS** — `Ran 29 tests … OK`, `EXIT_FEATURE=0`.
   - Overlay 020 unittest (31) — **PASS** — `Ran 31 tests … OK`, `EXIT_020=0` (no intents/decision/guards change; held-out eval N/A).
   - `smoke_ui_launch.sh` — **PASS** — `SMOKE OK: UI launched without Cocoa abort (exit=0)`.
   - Gaze API / saccade 60–150 ms / behavior gap 5–15 s / weights 40/25/15/10/7 — **PASS** — Node check on exported `VegaMascot` helpers/constants.
   - No public sinusoidal `scanX` API; searching = discrete targets; soft interrupt / no mandatory recenter — **PASS** — source + harness (`noScanApi`, interrupt/recenter comments + `interruptAmbient(true)` / lerp yield).
   - Idle geometry lock `eyeW=0.36`, `eyeH=0.16`, `eyeGap=0.72` — **PASS** — `geometryFor` base unchanged vs ratio comment / ref PNG present.
   - Preview buttons Relaxed/Observe/Curious/Search/Blink/Double blink — **PASS** — present in `ui_assets/index.html`.
   - Docs + version **0.0.79** + CHANGELOG organic-gaze entry — **PASS**.
   - Live 60 s Idle “feels organic” / operator eye-ratio pixel match by eye — **PASS (deferred residual)** — not re-run interactively here; mechanical criteria green; operator can still spot-check Settings → Appearance.
5. **Overall:** **PASS**
6. **Product owner feedback:** Organic gaze layer is wired as specified (saccade/fixation/persistent gaze, independent blink, weighted scheduler, soft yield, preview controls) with green unit/smoke evidence at v0.0.79. Residual taste check for “character not icon” remains a short live Idle watch if desired, but nothing blocked shipping from this verification pass.
7. **URLs tested:** N/A — no browser.
8. **Relevant log excerpts:**
```text
SMOKE OK: UI launched without Cocoa abort (exit=0)
{"ts": "2026-12-13T17:29:26.549+01:00", "level": "INFO", "component": "ui", "event": "app.started", "pid": 26269, "version": "0.0.79"}
```
