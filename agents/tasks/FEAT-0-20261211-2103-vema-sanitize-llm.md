# FEAT-0-20261211-2003-vema-sanitize-llm

## GitHub Issue
- **Number:** 0
- **Title:** VEMA sanitize/structure via Ollama (model from config)
- **Labels:** `phase2c,vema,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `ready-for-dev` (queued)
- **Priority:** P0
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

## Acceptance Criteria
- [ ] Returns structured title/prompt from mocked Ollama
- [ ] Model name read from config, not hard-coded constant for production default beyond config.toml
- [ ] Raw buffer never copied verbatim into `prompt` without model/rules pass in the happy path
- [ ] Unit tests green offline

## Testing instructions (020)
1. `.venv/bin/python -m unittest tests.test_vema_sanitize -q`
