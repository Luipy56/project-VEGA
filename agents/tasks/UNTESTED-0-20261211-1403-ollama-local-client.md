# FEAT-0-20261211-0005-ollama-local-client

## GitHub Issue
- **Number:** 0
- **Title:** Add local Ollama client + health check for context replies
- **URL:**
- **Labels:** `phase2,context,2b,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `untested`
- **Generated:** 2026-12-11T12:30Z
- **Priority:** P0
- **Assigned Agent:** `010-feature-coder` → `020-test` → `030` → `040`
- **Depends on:** none (install prerequisite)
- **Source:** Human Sentinel brief (2026-12-11) — Phase 2 Temporal Context
- **Version at dump:** `0.0.19`
- **Sentinel watch:** `sentinel-vega-phase2-20261211`

## Queue (operator 2026-12-11)

- Promoted with the rest of Phase 2 hold → active `agents/tasks/` queue.
- Process **one FEAT at a time** in filename order (`1401` … `1406`).
- Do **not** start this FEAT if an earlier `FEAT-0-20261211-14xx-*.md` still exists (not yet WIP/UNTESTED/CLOSED).
- Respect `Depends on` in Meta.

## Research
- Prefer Ollama HTTP for app integration (product brief).
- MLX-LM often faster on Apple Silicon; keep as fallback if latency fails — https://slavadubrov.com/blog/2025/05/10/local-llms-on-macos/
- Comparative study: https://arxiv.org/abs/2511.05502


## What's wrong / Why
2B needs generative LLM; Ollaya Laya cannot generate chat. Ollama preferred per brief; not installed on homemac yet.

## One-sentence diff
Add local Ollama client + health check for context replies.

## Plan (010)
**Root cause / approach:** Document `brew install ollama` (or official Mac app) + pull small model. Implement `context/ollama_client.py` (list/tags, generate chat, timeout). Config `[context] ollama_base_url=http://127.0.0.1:11434`, `ollama_model=...`. Do not call LLM from Always Listening path in this FEAT.
Research takeaway: Ollama = ergonomic local HTTP; MLX may be faster later — https://slavadubrov.com/blog/2025/05/10/local-llms-on-macos/


**Files (likely):**
- `context/ollama_client.py`
- `config.toml`
- `docs/phase2_ollama.md` (short install/run)
- `tests/test_ollama_client.py` (mock HTTP)


**Skills / docs to skim:**
- `AGENTS.md`, `docs/phase2_sentinel_plan.md`, `docs/phase2_temporal_context.md`
- `docs/stability_audit.md` (do not break Always Listening)

**Out of scope:** Maestro 2C; embeddings; disk persistence; cloud LLM; changing wake matching rules; implementing later FEATs in this same PR.

## Acceptance Criteria
- [x] Client unit tests with mocked HTTP
- [x] Health helper returns clear error if Ollama down (no crash)
- [x] Docs list install + model pull without secrets
- [x] No cloud endpoints
- [x] No calls from Always Listening hot path / no listen-loop health polling


## Implementation notes (010 — 2026-12-11)
- Added `context/ollama_client.py`: `OllamaClient` (list_models, health, chat, generate), `OllamaConfig.from_mapping`, module `health_check` — never raises on transport failure; loopback-only base URL guard.
- Config keys under `[context]`: `ollama_base_url`, `ollama_model`, `ollama_timeout_seconds` (default `qwen2.5:3b`).
- Docs: `docs/phase2_ollama.md`; status/index touch in `docs/phase2_temporal_context.md`, `AGENTS.md`, `agents/memory/MEMORY.md`.
- Exported from `context/__init__.py`. No `listen/` edits; AST import check in tests.
- GitHub issue #0 missing — could not add `agent:wip` / issue comment.

## Testing instructions (020)
1. `.venv/bin/python -m unittest tests.test_ollama_client tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order -q`
2. Confirm `git diff` has **no** changes under `listen/`
3. Skim `docs/phase2_ollama.md` — install + `ollama pull` with no secrets
4. Optional if Ollama installed: `.venv/bin/python -c "from context.ollama_client import health_check; print(health_check())"`

### 010 self-check (2026-12-11)
- Step 1: OK (`Ran 14` ollama + broader suite 73 tests green)
- No listen/ edits
- Loopback guard rejects cloud hosts


## Status
| Phase | Status |
|-------|--------|
| Created | ready (queued) |
| Development | done 2026-12-11 |
| Testing | |
| Closed | |
