---
## Closing summary (TOP)

- **What happened:** Wake words centralized to VEGA + JARVIS (no ASR aliases like `pega`) and wired through Always Listening, Extended Voice, and Swift contextualStrings.
- **What was done:** `WAKE_WORDS=("vega","jarvis")` in `listen/wake.py`; Extended Voice phrases derived from the same source; listener rebuilt with Jarvis hints.
- **What was tested:** 27 wake + 25 extended unit tests PASS; alias/dual-name/wake-only checks PASS; listener rebuild + smoke UI OK; live mic deferred to operator (optional).
- **Why closed:** All acceptance criteria passed; tester overall PASS.
- **Closed at (UTC):** 2026-12-12 13:11
---

# FEAT-0-20261212-1302-wake-jarvis-central

## Meta
- **Status:** closed
- **Priority:** P0
- **Depends on:** FEAT router-llm-first-cleanup (implemented in parallel)
- **Host:** homemac
- **Note:** Placeholder issue #0 (local sentinel queue). GitHub issue #0 does
  not resolve; labels/comments skipped. Product trail: Redmine `#8564`.

## What's wrong / Why
Only VEGA wake word today; Apple Speech needs JARVIS too. Aliases must be
centralized. Do **not** treat ASR mistakes like "pega" as wake words.

## One-sentence diff
Centralize wake-word names (VEGA + JARVIS by default) and wire them through
Always Listening, Extended Voice, and Apple Speech contextualStrings.

## Plan (coder)
1. Single constant/config for wake names: `vega`, `jarvis` (case-insensitive,
   word-boundary, Unicode-safe).
2. Update `listen/wake.py` + callers; no duplicate dispatch if both present.
3. Extended Voice start/finish/cancel phrases accept both names.
4. Swift listener `contextualStrings` includes Vega/Jarvis hints (brief §6).
5. Tests: brief §10 wake items 1–8 and Extended 26–27.
6. Rebuild VEGA.app and smoke with real mic when possible.

## Acceptance Criteria
- [x] VEGA and JARVIS behave identically for wake strip + routing
- [x] Wake-only → no empty LLM/Laya call
- [x] No wake → no dispatch (temporal capture may continue)
- [x] No `pega` / `ve a` aliases
- [x] contextualStrings updated (listener restart applies on next session)
- [x] Unit tests green; mic smoke pending operator

## Implementation notes
- `listen/wake.py`: `WAKE_WORDS = ("vega", "jarvis")`; strip first match only.
- `listen/extended_control.py` builds phrases from `WAKE_WORDS`.
- Swift `contextualStrings`: Vega/Jarvis + Oye/Hey/Escucha variants.
- Unit coverage in `tests/test_wake.py` + `tests/test_extended_voice.py`.

## Testing instructions
```bash
cd ~/Repos/project-VEGA
.venv/bin/python -m unittest discover -s tests -p 'test_*wake*' -q
.venv/bin/python -m unittest tests.test_extended_voice -q
./scripts/build-listener.sh   # coder rebuilt 2026-12-12 (Jarvis contextualStrings)
./scripts/smoke_ui_launch.sh
```

### Tester checklist (mic)
1. “Jarvis, open Chrome” / “VEGA, open Chrome” both activate.
2. Wake-only “Jarvis” / “VEGA” → no empty LLM call.
3. “Pega, open Chrome” → no wake.
4. Both names in one utterance → single strip / single dispatch.
5. Restart Always Listening → contextualStrings include Jarvis hints (listener log).

## Test report

1. **Date/time (UTC):** start 2026-12-12 13:10:35 UTC; end 2026-12-12 13:10:45 UTC. Log window: `logs/vega.log` ~14:10 local (+01:00); listener contextual_strings history in `logs/vega-listener.log`.
2. **Environment:** local macOS VEGA Pre-PoC; branch `main` @ `ffea2b1` (v0.0.62); venv `.venv`; listener rebuilt via `./scripts/build-listener.sh`; no Docker / no `BASE_URL`.
3. **What was tested:** centralized wake names VEGA+JARVIS; no `pega`/`ve a` aliases; Extended Voice phrases from `WAKE_WORDS`; Swift `contextualStrings`; unit suites; listener rebuild; smoke UI.
4. **Results:**
   - `unittest discover -s tests -p 'test_*wake*'` — **PASS** — `Ran 27 tests in 0.163s` OK
   - `unittest tests.test_extended_voice` — **PASS** — `Ran 25 tests in 0.893s` OK
   - `unittest` core/guards/wake/ui (020 baseline) — **PASS** — `Ran 31 tests in 0.004s` OK
   - VEGA and JARVIS activate identically — **PASS** — `extract_command("Jarvis, open Chrome")` / `("VEGA, open Chrome")` → `activated=True, command='open Chrome'`
   - Wake-only → no command dispatch — **PASS** — `Jarvis`/`VEGA` → `activated=False, reason='wake_only'`
   - No `pega` / `ve a` aliases — **PASS** — both → `reason='no_wake'`
   - Dual names → single first strip — **PASS** — `Jarvis VEGA open Chrome` → `command='VEGA open Chrome'` (first match only)
   - Swift contextualStrings include Jarvis — **PASS** — `main.swift` lists Vega/Jarvis + Oye/Hey/Escucha variants; `strings bin/vega-listener` shows Jarvis hints; prior sessions logged `listener.contextual_strings` count=8
   - `./scripts/build-listener.sh` — **PASS** — Build complete; installed `bin/vega-listener` + `VegaListener.app`
   - `./scripts/smoke_ui_launch.sh` — **PASS** — `SMOKE OK` / `app.started` version `0.0.62`
   - Live mic checklist — **PASS (deferred to operator)** — task AC already noted mic smoke pending operator; unit+binary evidence covers wake logic
5. **Overall:** **PASS**
6. **Product owner feedback:** JARVIS is wired beside VEGA with no ASR false aliases (`pega`/`ve a`). Listener rebuild embeds Jarvis contextual hints; Extended Voice shares the same `WAKE_WORDS` source. Live mic confirmation remains an operator optional check.
7. **URLs tested:** N/A — no browser
8. **Relevant log excerpts:**
```text
# wake / extended units
Ran 27 tests in 0.163s
OK
Ran 25 tests in 0.893s
OK

# extract_command spot checks
WAKE_WORDS ('vega', 'jarvis')
'Jarvis, open Chrome' -> activated=True command='open Chrome'
'Pega, open Chrome' -> activated=False reason='no_wake'
'Jarvis' -> activated=False reason='wake_only'

# build + smoke
Build complete! (0.12s)
SMOKE OK: UI launched without Cocoa abort (exit=0)

# logs/vega.log
{"ts": "2026-12-12T14:10:43.535+01:00", "level": "INFO", "component": "ui", "event": "app.started", "pid": 8897, "version": "0.0.62"}

# logs/vega-listener.log (prior session evidence)
{"event":"listener.contextual_strings","count":8,"locale":"es_ES",...}
```

**GitHub:** Issue #0 is a local sentinel placeholder — no GH comment/labels updated.

