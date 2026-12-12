---
## Closing summary (TOP)

- **What happened:** Extended Voice Request Mode was implemented so long multi-fragment spoken prompts can accumulate without mid-pause auto-dispatch, then submit once on finish.
- **What was done:** Added deterministic start/finish/cancel control phrases, `ActiveRequestBuffer` state machine, UI capture chrome (Send/Cancel), wake-arm split-start handling, and finish-after-limit fold-in (v0.0.58→0.0.59) without changing short-command Always Listening.
- **What was tested:** Offline unit suites (extended_voice/wake/wake_arm/listen_buffer_wire, orchestrate/recall, core/guards/wake/ui_launch) + smoke UI — all PASS; live Apple mic optional path skipped.
- **Why closed:** All acceptance criteria met; tester overall PASS at v0.0.59.
- **Closed at (UTC):** 2026-12-12 03:10
---

# CLOSED-0-20261212-0255-extended-voice-request

## GitHub Issue
- **Number:** 0 (local FEAT queue — `gh` auth unavailable on homemac at create time; skip `gh issue comment` / labels until issue exists)
- **Title:** Extended Voice Request Mode (multi-fragment long prompts)
- **Labels:** `always-listen,voice,asr,ui,sentinel`
- **Created:** 2026-12-12

## Meta
- **Status:** `closed`
- **Priority:** P0
- **Depends on:** Always Listening wake-arm (v0.0.54+), live transcript UI, Laya→LLM soft miss (v0.0.53+), recall-context pack (v0.0.56+) — do not regress those
- **Sentinel watch:** `sentinel-vega-extended-voice-20261212`
- **Source:** Operator brief — Extended Voice Request Mode (2026-12-12)
- **Amends:** `listen/manager.py`, wake/control layer, `ui.py` / `ui_assets/*`, optional `native/VegaListener` contextualStrings only
- **Assigned Agent:** `020-tester` (after 002 coder re-queue)

## Research
- Apple Speech silence restarts split long explanations into many finals. Today each wake/command final can auto-dispatch; pauses must **not** submit mid-dictation.
- Need a second interaction style beside short “VEGA, …” auto-dispatch:
  1. **Short:** unchanged (wake → one command → pipeline).
  2. **Extended:** activate capture → accumulate ASR finals → user finishes → one submit.
- Control phrases are **deterministic VEGA control layer** (not Laya, not Qwen):
  - Start: `VEGA, escucha esto` / `Escucha, VEGA` / `Escúchame, VEGA` (+ accents/punct/case; reasonable ASR slips only — do **not** open fuzzy wake for VEGA alone).
  - Finish: `VEGA, he terminado` (strip control phrase; submit assembled text once).
  - Cancel: `VEGA, cancela` (discard; no Laya/Qwen/tools).
- **ActiveRequestBuffer** ≠ Temporal Context Buffer. Active = CURRENT_REQUEST only. Temporal = HISTORICAL_CONTEXT when orchestration needs it. Do not dump active capture into history pack for the same turn. No persistent storage of active request.
- State machine (one active extended request): `idle` → `capturing` → `submitting` → `completed` | `cancelled` | `error`.
- UI: compact Liquid Glass — Capturing indicator, accumulated text, partial line, elapsed timer, Send + Cancel. Keep manual `#command` independent; live transcript already exists — extend it, do not invent a chat UI.
- Safety: no tools / no Qwen during capture; Preview/Execute only on final submit; configurable max duration / size / inactivity — on limit, **surface** to user (do not silent-drop); AL disable / listener restart / app quit must cancel or freeze safely without double-submit.
- Engines: Apple + Whisper according to real event capabilities (partials vs finals).
- Optional: add start/finish/cancel phrases to Apple `contextualStrings` (already has Vega / Oye Vega / Hey Vega).

## What's wrong / Why
Long spoken prompts are fragmented by ASR session boundaries; users cannot dictate multi-sentence requests without premature auto-dispatch or losing mid-speech. Apple wake-arm also split start phrases (`VEGA` + `escucha esto`) into a false short command.

## One-sentence diff
Add Extended Voice Request Mode: deterministic start/finish/cancel control phrases, an ActiveRequestBuffer + state machine, UI capture chrome, and a single pipeline submit of the assembled request — without changing short-command Always Listening.

## Acceptance Criteria
- [x] All three activation phrases start Extended Request Mode
- [x] Many Apple finals + pauses → one assembled request (no mid-pause submit) *(offline simulated; live optional)*
- [x] `VEGA, he terminado` submits exactly once
- [x] `VEGA, cancela` discards with no Laya/Qwen/tools
- [x] Visible Send / Cancel while capturing
- [x] Short “VEGA, …” commands still auto-process when idle
- [x] Zero Qwen/Ollama calls during `capturing` (assert via mock/logs)
- [x] Final assembled request reaches existing route/LLM pipeline
- [x] Partials do not duplicate into ActiveRequestBuffer
- [x] Capture + live feedback work with `#command` focused *(UI independent of focus; live glance optional)*
- [x] Listener restart / AL off / quit do not double-submit
- [x] Temporal buffer remains separate; active request not duplicated into history for that submit
- [x] Negative ambient phrases do not start Extended Mode
- [x] Apple + Whisper supported per engine capabilities *(offline Whisper finals path covered)*
- [x] Offline unit tests green; smoke UI launch OK; manual mic validation notes in Testing instructions
- [x] Apple wake-arm split `VEGA` → `escucha esto` / `escúchame` starts Extended Mode (does not fire short command)
- [x] Trailing finish content still folds in after a capture limit error

## Implementation notes (010 / 002)

**v0.0.58 (initial):**
- `listen/extended_control.py` — `classify_control` start/finish/cancel (+ trailing finish).
- `listen/active_request.py` — `ActiveRequestBuffer` state machine, overlap dedupe, limit surface.
- `listen/manager.py` — consume finals while capturing; no Temporal dump / no `on_command` until finish; AL-off / restart / shutdown cancel.
- UI: `#extended-capture` + Send/Cancel (`extended_voice_finish` / `extended_voice_cancel`); `[extended_voice]` config.
- Apple `contextualStrings` hints for control phrases; README + CHANGELOG.

**v0.0.59 (WIP rework after offline-only test FAIL):**
- `append_final(..., allow_error=True)` so trailing “he terminado” content still folds after a duration/char/inactivity limit.
- `is_start_remainder` + armed path: `VEGA` then `escucha esto` / `escúchame` starts capture instead of short-command follow-through (Apple silence restart).
- Extra unit coverage: armed split start, unarmed remainder negative, Whisper finals accumulate, finish-after-limit.

## Files modified
- `listen/extended_control.py`, `listen/active_request.py`, `listen/manager.py`, `listen/__init__.py`
- `ui.py`, `ui_assets/{index.html,styles.css,app.js}`
- `config.toml`, `native/VegaListener/.../main.swift` + rebuilt listener
- `tests/test_extended_voice.py`
- `CHANGELOG.md`, `version.py` (0.0.59), README Always Listening note

## Do NOT modify
- Laya catalogue / training
- Qwen identity/orchestration prompt architecture (beyond passing CURRENT_REQUEST as today)
- VEMA path

## Testing instructions (020)

### Offline (required for PASS)

```bash
cd ~/Repos/project-VEGA
.venv/bin/python -m unittest tests.test_extended_voice tests.test_wake tests.test_wake_arm tests.test_listen_buffer_wire -q
.venv/bin/python -m unittest tests.test_orchestrate tests.test_recall_number_context -q
.venv/bin/python -m unittest tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order -q
./scripts/smoke_ui_launch.sh
```

Expect: all OK; `SMOKE OK`. Confirm logs can show `extended.start` with `via=phrase|armed_remainder`, `extended.append` (len only), `extended.finish` / `extended.cancel` / `extended.limit`. Confirm no `orch` / Ollama during capturing in unit mocks.

**FAIL offline if:** mid-capture `on_command`, double submit, ambient start, wake-arm `escucha esto` fires as short command, or smoke Cocoa abort.

### Live (optional — homemac Apple Speech; do not FAIL overall if skipped)

Always Listening ON (Apple), Temporal Context as desired:

1. “VEGA, escucha esto” → Capturing UI; speak 3+ sentences with pauses → text accumulates; no Response Panel mid-way.
2. Also try split: say “VEGA” (pause) then “escucha esto” → must enter Capturing (not a short command).
3. “VEGA, he terminado” → single submit; Response Panel answers the full ask.
4. Cancel path: start → speak → “VEGA, cancela” → discarded.
5. Short command still works: “VEGA, quién eres” while idle.
6. Focus `#command` during capture → live capture UI still updates.
7. Optional: Whisper engine smoke for finals-only accumulation.

### Prior test report (2026-12-12, live skipped → WIP)

Offline units + smoke **PASS** at v0.0.58; live mic **not run**. Product note: no other product gaps found then; coder added v0.0.59 wake-arm + finish-after-limit hardening before this UNTESTED re-queue.

## Coder verify (2026-12-12, v0.0.59)

```
tests.test_extended_voice + wake/wake_arm/listen_buffer_wire — OK (49)
tests.test_orchestrate + recall_number_context — OK (27)
overlay core/guards/wake/ui_launch — OK (25)
smoke_ui_launch — SMOKE OK
```

## Test report

1. **Date/time (UTC):** start 2026-12-12 03:09:11 UTC — end 2026-12-12 03:09:23 UTC. Log window: `logs/vega.log` ~04:09:13–04:09:16 local (+01) during unit + smoke (pid 8072 / 8159).
2. **Environment:** homemac local Mac app; branch `main`; version **0.0.59**; no Docker / no `BASE_URL`. Git sync: `Already up to date.` Issue #0 — skipped `gh` labels/comments.
3. **What was tested:** Offline required suite from Testing instructions (extended_voice + wake/wake_arm/listen_buffer_wire; orchestrate + recall_number_context; core/guards/wake/ui_launch; smoke_ui_launch). Live Apple mic path **skipped** (optional; does not fail overall).
4. **Results:**
   - Extended + wake/wake_arm/listen_buffer_wire unit suite — **PASS** (49 OK, 0.955s)
   - Orchestrate + recall_number_context — **PASS** (27 OK)
   - Overlay core / laya_guards / wake / ui_launch_order — **PASS** (25 OK)
   - `smoke_ui_launch.sh` — **PASS** (`SMOKE OK`, exit=0; no Cocoa abort)
   - Log evidence `extended.start` via `armed_remainder` and `phrase`; `extended.append` (len only); `extended.finish` / `extended.cancel` / `extended.limit` — **PASS** (unit run pid 8072)
   - Mid-capture pipeline / double-submit / ambient start / wake-arm short-command false fire — **PASS** (covered by unit mocks; no FAIL criteria hit)
   - Live mic multi-sentence capture — **SKIP** (optional)
5. **Overall:** **PASS**
6. **Product owner feedback:** v0.0.59 offline verification is green: wake-arm split start (`via=armed_remainder`), finish-after-limit fold-in, cancel/AL-off, Whisper finals accumulation, and short-command idle path all hold under unit mocks with smoke UI clean. Live Apple Speech multi-pause dictation remains the only unexercised optional check on homemac.
7. **URLs tested:** N/A — no browser
8. **Relevant log excerpts:**
```
{"event": "extended.start", "engine": "apple", "via": "armed_remainder"}
{"event": "extended.start", "engine": "apple", "via": "phrase"}
{"event": "extended.append", "text_len": 13, "engine": "apple"}
{"event": "extended.limit", "reason": "max_duration", "engine": "apple"}
{"event": "extended.finish", "text_len": 26, "via": "voice_finish"}
{"event": "extended.cancel", "reason": "voice_cancel"}
{"event": "extended.cancel", "reason": "always_listen_off"}
{"event": "extended.start", "engine": "whisper", "via": "phrase"}
{"event": "app.started", "version": "0.0.59"}
SMOKE OK: UI launched without Cocoa abort (exit=0)
```
