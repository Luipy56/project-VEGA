# FEAT-0-20261212-0255-extended-voice-request

## GitHub Issue
- **Number:** 0 (local FEAT queue — `gh` auth unavailable on homemac at create time; skip `gh issue comment` / labels until issue exists)
- **Title:** Extended Voice Request Mode (multi-fragment long prompts)
- **Labels:** `always-listen,voice,asr,ui,sentinel`
- **Created:** 2026-12-12

## Meta
- **Status:** `feat` / ready-for-dev
- **Priority:** P0
- **Depends on:** Always Listening wake-arm (v0.0.54+), live transcript UI, Laya→LLM soft miss (v0.0.53+), recall-context pack (v0.0.56+) — do not regress those
- **Sentinel watch:** `sentinel-vega-extended-voice-20261212`
- **Source:** Operator brief — Extended Voice Request Mode (2026-12-12)
- **Amends:** `listen/manager.py`, wake/control layer, `ui.py` / `ui_assets/*`, optional `native/VegaListener` contextualStrings only
- **Assigned Agent:** `010-feature-coder`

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
Long spoken prompts are fragmented by ASR session boundaries; users cannot dictate multi-sentence requests without premature auto-dispatch or losing mid-speech.

## One-sentence diff
Add Extended Voice Request Mode: deterministic start/finish/cancel control phrases, an ActiveRequestBuffer + state machine, UI capture chrome, and a single pipeline submit of the assembled request — without changing short-command Always Listening.

## Plan (010)
1. **Control parser** (new small module e.g. `listen/extended_control.py`): detect start / finish / cancel on normalized finals; never treat mid-sentence content as control unless standalone (or trailing control after content — finish must support “ … he terminado” on last fragment). Unit-test positives/negatives from the brief.
2. **ActiveRequestBuffer** + state machine in Always Listening path (`listen/manager.py` or sibling): append finalized fragments in order; dedupe overlaps; ignore partials for buffer body (show partials in UI only); no `on_command` / no Laya during `capturing`.
3. **Wire finish** → existing `begin_request` / `process_text` once with assembled text as CURRENT_REQUEST; cancel clears buffer; preserve wake-arm short-command path when `idle`.
4. **UI** (`ui_assets/index.html`, `styles.css`, `app.js`, `ui.py` snapshot): Capturing pill/timer, accumulated + partial, Send/Cancel buttons calling pywebview API; focus-safe (do not write into manual command).
5. **Config** in `config.toml` `[always_listen]` or `[extended_voice]`: max_seconds, max_chars, inactivity_seconds; on limit → UI error/prompt, not silent discard.
6. **contextualStrings** (optional small Swift + rebuild listener): add “escucha esto”, “Escúchame”, “he terminado”, “cancela” style hints.
7. **Tests:** unit state machine + control phrases + no Qwen during capture (mock); buffer separation; short-command regression (`test_wake`, `test_wake_arm`).
8. **Docs:** short note in README Always Listening section; CHANGELOG + version bump.
9. **Validate on homemac** VEGA.app with Apple Speech (and Whisper if practical).

## Out of scope
- Retrain Laya / change Qwen identity prompts / VEMA.
- Fuzzy wake aliases for VEGA→VE / pega (separate problem).
- Persistent disk storage of captures.
- New chat transcript UI.

## Acceptance Criteria
- [ ] All three activation phrases start Extended Request Mode
- [ ] Many Apple finals + pauses → one assembled request (no mid-pause submit)
- [ ] `VEGA, he terminado` submits exactly once
- [ ] `VEGA, cancela` discards with no Laya/Qwen/tools
- [ ] Visible Send / Cancel while capturing
- [ ] Short “VEGA, …” commands still auto-process when idle
- [ ] Zero Qwen/Ollama calls during `capturing` (assert via mock/logs)
- [ ] Final assembled request reaches existing route/LLM pipeline
- [ ] Partials do not duplicate into ActiveRequestBuffer
- [ ] Capture + live feedback work with `#command` focused
- [ ] Listener restart / AL off / quit do not double-submit
- [ ] Temporal buffer remains separate; active request not duplicated into history for that submit
- [ ] Negative ambient phrases do not start Extended Mode
- [ ] Apple + Whisper supported per engine capabilities
- [ ] Offline unit tests green; smoke UI launch OK; manual mic validation notes in Testing instructions

## Testing instructions (020)

### Offline (required)

```bash
cd ~/Repos/project-VEGA
.venv/bin/python -m unittest tests.test_extended_voice tests.test_wake tests.test_wake_arm tests.test_listen_buffer_wire -q
.venv/bin/python -m unittest tests.test_orchestrate tests.test_recall_number_context -q
./scripts/smoke_ui_launch.sh
```

Expect: all OK; `SMOKE OK`.

### Live (required for close — mic)

Always Listening ON (Apple), Temporal Context as desired:

1. “VEGA, escucha esto” → Capturing UI; speak 3+ sentences with pauses → text accumulates; no Response Panel mid-way.
2. “VEGA, he terminado” → single submit; Response Panel answers the full ask.
3. Repeat with cancel path: start → speak → “VEGA, cancela” → discarded.
4. Short command still works: “VEGA, quién eres” while idle.
5. Focus `#command` during capture → live capture UI still updates.
6. Optional: Whisper engine smoke for finals-only accumulation.

### Logs (no private transcript at INFO)
- Prefer phase/state events: `extended.start`, `extended.append` (len only), `extended.finish`, `extended.cancel`, `extended.limit`.
- Confirm no `orch` / Ollama during capturing.

## Implementation notes (010)
_(coder fills)_

## Files to modify (expected)
- `listen/extended_control.py` (new), `listen/manager.py`, `listen/__init__.py`
- `ui.py`, `ui_assets/{index.html,styles.css,app.js}`
- `config.toml` (+ config load helpers if any)
- `native/VegaListener/.../main.swift` + rebuild `bin/vega-listener` (optional hints)
- `tests/test_extended_voice.py` (new)
- `CHANGELOG.md`, `version.py`, brief README Always Listening note

## Do NOT modify
- Laya catalogue / training
- Qwen identity/orchestration prompt architecture (beyond passing CURRENT_REQUEST as today)
- VEMA path
