# FEAT-0-20261211-2301-llm-response-panel

## GitHub Issue
- **Number:** 0
- **Title:** VEGA Response Panel for visible Qwen / LLM replies
- **Labels:** `phase2,ui,llm,qwen,usability,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `ready-for-dev` (queued)
- **Priority:** P0 (High — prerequisite for manual Qwen evaluation)
- **Depends on:** FEAT 2201 CLOSED (qwen3.5:9b + think=false)
- **Sentinel watch:** `sentinel-vega-response-panel-20261211`
- **Source:** Operator brief — FEAT: LLM Response Panel (2026-12-11)

## Research
- Qwen can already generate via the existing pipeline (`result_text` / context reminder path), but the Liquid Glass UI does not surface those replies clearly enough for manual testing.
- Reuse existing LLM pipeline and events. Do **not** make a second inference call only to display text.
- Design: compact Liquid Glass; not a full chat app. No TTS, no streaming, no conversation history, no new VEMA features.
- Model: `qwen3.5:9b` via config; Laya stays local tools. Always Listening / Dictation paths must keep working.

## What's wrong / Why
Without a visible **VEGA Response** section, the operator cannot evaluate Qwen 3.5 9B behavior in the app.

## One-sentence diff
Add a VEGA Response panel that shows the user-facing LLM reply with Generating / Completed / Failed / Timeout states.

## Plan (010)
1. Inspect `ui.py`, `ui_assets` / `index.html` (or equivalent), and the wake/router outcome path that already returns `result_text` / intent labels.
2. Add a clearly labeled **VEGA Response** section in the existing compact window (scroll/expand for long text; selectable + copyable).
3. Wire lifecycle states: Generating, Completed, Failed, Timeout. Guard against stale async overwrites (request id / generation token).
4. Distinguish sources: local tool result vs Qwen-generated vs future Maestro; never present planned/delegated action as executed. Keep Preview/Execute behavior.
5. Optional diagnostics (model name, latency) in the existing diagnostics area only — separate from the natural-language answer. Never show hidden reasoning / raw think as the user answer.
6. Graceful handling: Ollama down, empty/malformed/Unicode/long responses; UI stays responsive during inference.
7. Automated tests where practical (panel state machine / stale-guard); manual checklist for typed + Dictation + Always Listening.
8. Bump version + CHANGELOG; keep scope minimal (no temporal-engine / Laya / VEMA protocol changes unless a tiny glue hook is required).

**Out of scope:** TTS; streaming tokens; chat history; live Maestro transport; new VEMA protocol work; pulling extra models.

## Acceptance Criteria
- [ ] Contextual Qwen reply appears readable in **VEGA Response**
- [ ] Local Laya/tool commands still work without requiring the LLM
- [ ] Loading and error states are visible and recoverable
- [ ] Responses stay tied to their originating request (no stale overwrite)
- [ ] Empty / long / Unicode responses handled
- [ ] App remains responsive during inference
- [ ] Phase 1 privacy + wake/execute safeguards unchanged
- [ ] Offline unit tests still green

## Testing instructions (020)
1. Trigger a context reminder / contextual Qwen path; confirm panel shows Generating → Completed with the reply text.
2. Run a local tool command; confirm tool result still works and source is not mislabeled as Qwen success for a plan-only action.
3. Stop Ollama / force timeout; confirm Failed/Timeout UI and recovery after Ollama returns.
4. Overlap two requests quickly; confirm only the latest valid response sticks.
5. `.venv/bin/python -m unittest` for touched modules (offline).
