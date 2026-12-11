---
## Closing summary (TOP)

- **What happened:** Phase 2C VEMA sanitize/structure via Ollama closed after tester PASS.
- **What was done:** Added `context/vema_sanitize.py` (strict JSON title/prompt, config model with fallback chain) and mocked-HTTP unit tests.
- **What was tested:** `tests.test_vema_sanitize` (14) + optional VEMA suite (33) — all PASS offline; model stays config-driven.
- **Why closed:** All acceptance criteria passed.
- **Closed at (UTC):** 2026-12-11 17:17
---

# UNTESTED-0-20261211-2103-vema-sanitize-llm

## GitHub Issue
- **Number:** 0
- **Title:** VEMA sanitize/structure via Ollama (model from config)
- **Labels:** `phase2c,vema,sentinel`
- **Created:** 2026-12-11
- **Note:** No GitHub issue #0 exists; label/`gh issue comment` skipped (Sentinel placeholder). Product trail: Redmine `#8564`.

## Meta
- **Status:** `implemented` (awaiting tester)
- **Priority:** P0
- **Assigned Agent:** `010-feature-coder` → `020-test` → `030` → `040`
- **Depends on:** FEAT-0-20261211-2001
- **Sentinel watch:** `sentinel-vega-phase2c-20261211`

## Queue (operator 2026-12-11)

- Phase 2C / VEMA stub wiring. Model + live transport TBD.
- Process one FEAT at a time in filename order (2101-2106).
- Do not start if an earlier FEAT-0-20261211-21xx still exists.

## What's wrong / Why
2C needs title/prompt sanitization from wake text + optional context. Model must be swappable while we evaluate.

## One-sentence diff
VEMA sanitize/structure via Ollama (model from config).

## Plan (010)
Add `context/vema_sanitize.py` that calls existing `OllamaClient` with a strict system prompt: output JSON `{title, prompt}` only; treat user/context as data. Config `[vema] ollama_model=...` (default small; document “evaluate separately”). Mock HTTP in tests; live optional.

**Out of scope:** Maestro transport; locking a “best” model in code comments as permanent.

## What changed (010)

- Added `context/vema_sanitize.py`: `sanitize_for_maestro`, `resolve_vema_ollama_model` / `ollama_client_for_vema`, strict system prompt, JSON parse (incl. fenced), no raw-buffer fallback on failure.
- `[vema] ollama_model` empty → falls back to `[context] ollama_model` (documented in `config.toml` + `docs/vema_protocol.md`).
- Exported sanitize helpers from `context/__init__.py`.
- Pointed Phase 2C docs at sanitize module.
- Added `tests/test_vema_sanitize.py` (mocked HTTP; offline).

## Acceptance Criteria
- [x] Returns structured title/prompt from mocked Ollama
- [x] Model name read from config, not hard-coded constant for production default beyond config.toml
- [x] Raw buffer never copied verbatim into `prompt` without model/rules pass in the happy path
- [x] Unit tests green offline

## Testing instructions (020)

1. `.venv/bin/python -m unittest tests.test_vema_sanitize -q`
2. Confirm `config.toml` `[vema] ollama_model` is empty (fallback) or a local tag; no winner baked into Python constants beyond `DEFAULT_MODEL` fallback chain.
3. Optional regression:  
   `.venv/bin/python -m unittest tests.test_maestro_client tests.test_vema_schema tests.test_vema_sanitize -q`
4. Confirm no listen/ / Ollaya decide / live Maestro transport changes for this task.
5. Live Ollama (optional): with a pulled model, call `sanitize_for_maestro("VEGA, ask Maestro to note Phase 2C stub status")` and check `ok` + non-empty title/prompt.

## Test report

1. **Date/time (UTC):** 2026-12-11 17:16:16 – 17:16:19 UTC. Log window: local unittest (mocked HTTP).
2. **Environment:** macOS local; branch `main`; venv `.venv`. Live Ollama not required for pass criteria.
3. **What was tested:** `tests.test_vema_sanitize`; config model empty→fallback; no hard-coded production winner beyond DEFAULT_MODEL chain; optional VEMA unit regression; no listen/Ollaya decide edits.
4. **Results:**
   - `tests.test_vema_sanitize` (14 tests) — **PASS** — `Ran 14 tests … OK`
   - `[vema] ollama_model` empty (fallback) — **PASS** — `vema.ollama_model=''`, falls back to `context.ollama_model='qwen2.5:3b'` / `DEFAULT_MODEL`
   - No baked-in production model constant beyond fallback chain — **PASS** — resolve path uses config then `DEFAULT_MODEL`
   - Optional `test_maestro_client`+`test_vema_schema`+`test_vema_sanitize` — **PASS** — `Ran 33 tests … OK`
   - No listen/ / Ollaya decide / live Maestro transport edits — **PASS** — clean for those paths
5. **Overall:** **PASS**
6. **Product owner feedback:** Sanitize path returns structured title/prompt via mocked Ollama and keeps the model swappable through config. Offline unit coverage is solid for Phase 2C wiring.
7. **URLs tested:** N/A — no browser
8. **Relevant log excerpts:**
```
Ran 14 tests in 0.001s
OK
vema.ollama_model= ''
context.ollama_model= 'qwen2.5:3b'
```
