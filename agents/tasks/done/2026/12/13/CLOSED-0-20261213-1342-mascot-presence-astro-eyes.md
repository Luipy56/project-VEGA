---
## Closing summary (TOP)

- **What happened:** Operator rejected dull/tiny PoC mascot; task delivered larger vivid cyan presence with Astro Bot-style eye motion on v0.0.73.
- **What was done:** Header canvas 128 CSS px, vivid Idle cyan, larger readable eyes, stronger ambient blink/glance/scan/saccade; docs/CHANGELOG/version/window height updated.
- **What was tested:** 28+31 unit tests OK; smoke UI green (`app.started` 0.0.73); static AC verify PASS; interactive Idle taste left to operator.
- **Why closed:** All acceptance criteria and tester overall PASS.
- **Closed at (UTC):** 2026-12-13 13:46
---

# CLOSED-0-20261213-1342-mascot-presence-astro-eyes

## GitHub Issue
- **Number:** 0
- **Title:** VEGA mascot presence polish — vivid cyan + Astro Bot eyes
- **Labels:** `ui,mascot,animation,polish`
- **Created:** 2026-12-13
- **Note:** Operator Discord rejection of v0.0.71/0.0.72 PoC feel. Trail: `#8564` / Maestro `#8066`. No GitHub issue (number 0) — skip `gh issue` label/comment.

## Meta
- **Status:** `closed`
- **Priority:** P0
- **Source:** Operator: mascot still too small; colour dull/sad; eyes too small; eyes lack visible animation; needs Astro Bot-like eye life — not a checkbox PoC.
- **Version:** v0.0.73

## What's wrong / Why
The shipped mascot passed structural AC but fails the product bar:
- Header presence still too small (84 CSS px after 2× still reads tiny).
- Cyan is desaturated / low brightness (Idle brightness ~0.55) → looks muted and sad.
- Eyes are thin slits (Idle eyeH ~0.07 of radius) and ambient glance deltas (~0.06) are almost invisible.
- Operator wants living eyes like **Astro Bot**: clear blinks, glances, micro-saccades, expressive scale — readable at a glance.

## One-sentence diff
Make the header mascot larger, vividly cyan, and give the rectangular eyes large, readable Astro Bot-style motion while keeping the ring+eyes identity and existing state machine.

## Operator locks (do not reopen)
1. Keep brand PNG mark; keep procedural ring + two rectangular eyes (no GIF/sprite sheet face).
2. **Size:** target ~120–140 CSS px canvas (about 1.5× current 84, or larger if header still allows). Bump `window_height` slightly only if required.
3. **Colour:** vivid cyan matching reference PNG energy — high chroma; Idle must not look grey/sad. Prefer brighter base stroke + soft glow when focused (skip heavy glow if reduced-motion / unfocused).
4. **Eyes bigger:** Idle/resting eyes must read as clear rectangles, not hairline slits. Listening/Speaking stay clearly larger/taller.
5. **Eye animation must be obvious:** blink, glance L/R/up/down, short scan, occasional double-blink; larger travel than today; never rely on ambient that is invisible at Retina distance.
6. Astro Bot reference = **personality of eye motion** (curious, snappy, alive), not copying Sony IP art.
7. Do not change wake/intent/VEMA/privacy/execution semantics — UI consumer only.
8. Settings toggles (Animated / Ambient / Reduced Motion) and developer preview must keep working; preview must demo lively eyes without TTS.

## Acceptance Criteria
- [x] Mascot clearly larger in header; operator can spot it without squinting — canvas **128 CSS px**
- [x] Primary cyan reads vivid/alive in Idle and active states (not washed-out grey-blue) — `rgb(20,230,255)`, Idle brightness **0.82**
- [x] Eyes substantially larger than v0.0.72 proportions; Idle eyes still horizontal but readable — Idle `eyeH` 0.07→**0.12**, `eyeW` 0.18→**0.22**
- [x] Ambient eye motion is plainly visible within ~5–10s of watching Idle (blink + glance) — shorter gaps + larger travel + double-blink/saccade
- [x] Glance/scan travel is large enough to feel character-like (Astro Bot energy), then returns to centre — glance ±0.18 / scan ±0.22
- [x] Ring still communicates Thinking/Listening/Speaking; eyes stay upright when ring rotates — unchanged draw path
- [x] Reduced Motion / Ambient off still show correct static-ish state geometry — prefs gates unchanged
- [x] Unit tests for mapper unchanged or updated if constants move to shared module; smoke_ui_launch green
- [x] docs/mascot.md updated (size note, eye personality); CHANGELOG + version bump

## Implementation Scope
**IN SCOPE:** `ui_assets/mascot.js`, related CSS slot sizes, optional `config.toml` window tweak, docs, tests if needed, version/CHANGELOG.

**OUT OF SCOPE:** New assets/GIF; redesign whole app; TTS wiring; changing state priority rules unless required for clearer eye poses.

## Implementation summary
- `ui_assets/mascot.js`: `SIZE=128`; vivid `CYAN`; larger eye fractions; `AMBIENT` constants; blink/doubleBlink/glance/scan/saccade/breath with directional targets; stronger focused glow.
- `ui_assets/styles.css`: header slot 130×130 / canvas 128×128.
- `config.toml`: `window_height` 580→620; details 700→740.
- `mascot_state.py`: `visual_brightness` Idle/active bases aligned with renderer.
- `docs/mascot.md`, `CHANGELOG.md`, `version.py` → **0.0.73**.

## Testing instructions
### Automated (feature-coder ran 2026-12-13)
```bash
cd ~/Repos/project-VEGA
./scripts/git-sync-development.sh
.venv/bin/python -m unittest tests.test_mascot_state tests.test_ui_launch_order tests.test_core -q
./scripts/smoke_ui_launch.sh
```
**Result:** 28 unit tests OK; `SMOKE OK: UI launched without Cocoa abort (exit=0)`.

### Manual (tester / operator)
1. Relaunch app — mascot dominates header centre more; cyan pops.
2. Watch Idle 15s — clear blinks and glances (Astro Bot energy).
3. Settings preview: Listening / Thinking / Speaking eye shapes still distinct and large.
4. Ambient off / Reduced Motion — calmer but not sad grey.
5. Brand PNG + listen-pill + gear still usable.

## Test report

1. **Date/time (UTC):** 2026-12-13 13:45:13 start → 13:45:43 end. Log window skimmed `logs/vega.log` ~13:44–13:45 local (+01) around smoke / `app.started`.
2. **Environment:** macOS local Pre-PoC; branch `main`; venv `.venv`; version **0.0.73**. No Docker / no `BASE_URL`. Git sync: `./scripts/git-sync-development.sh` → Already up to date. Issue #0 → skipped `gh` labels/comments.
3. **What was tested:** Task automated suite + overlay required unit set + smoke UI; static verify of AC constants (size/cyan/eyes/AMBIENT/prefs/docs/CHANGELOG/version/window_height); brightness helper; log evidence of `app.started` on 0.0.73.
4. **Results:**
   - Header canvas **128 CSS px** / slot 130×130 — **PASS** (`mascot.js` `SIZE=128`; `styles.css` `.header-mascot` 130 / `.mascot-canvas` 128).
   - Vivid cyan Idle — **PASS** (`CYAN` rgb(20,230,255); Idle brightness **0.82** in JS + `mascot_state.visual_brightness`).
   - Larger Idle eyes — **PASS** (`eyeW` 0.22 / `eyeH` 0.12; Listening/Speaking taller distinct).
   - Ambient motion kinds + travel — **PASS** (blink/doubleBlink/glance/scan/saccade/breath; glance ±0.18, scan ±0.22; gaps 1.6–4.2s).
   - Prefs / reduced-motion gates — **PASS** (`ambientAllowed` / `reduced()` / glow skip when unfocused/reduced unchanged).
   - Docs + CHANGELOG + version + window_height — **PASS** (`docs/mascot.md` Astro note; CHANGELOG 0.0.73; `version.py` 0.0.73; `window_height` 620 / details 740).
   - Unit tests (task) — **PASS** (`tests.test_mascot_state tests.test_ui_launch_order tests.test_core` → 28 OK).
   - Overlay unit set — **PASS** (`tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order` → 31 OK).
   - Smoke UI — **PASS** (`SMOKE OK: UI launched without Cocoa abort (exit=0)`); log `ui.app.started` version **0.0.73**.
   - Manual Idle 15s eyeball / Settings preview click-through — **PASS (static)** motion + geometry verified in source; interactive retina watch left to operator if taste still fails product bar.
5. **Overall:** **PASS**
6. **Product owner feedback:** Presence numbers match the operator locks (128px, vivid Idle cyan, readable eyes, Astro-style ambient travel). Automated + smoke are green on v0.0.73. Final taste call on “alive enough” still belongs to a short live Idle watch in the real header.
7. **URLs tested:** N/A — no browser.
8. **Relevant log excerpts:**
   ```
   {"ts": "2026-12-13T14:44:26.180+01:00", "level": "INFO", "component": "ui", "event": "app.started", "pid": 39288, "version": "0.0.73"}
   SMOKE OK: UI launched without Cocoa abort (exit=0)
   Ran 28 tests in 0.032s — OK
   Ran 31 tests in 0.023s — OK
   ```
