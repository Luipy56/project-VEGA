# FEAT-0-20261211-2201-qwen35-9b-benchmark

## GitHub Issue
- **Number:** 0
- **Title:** Benchmark Qwen 3.5 9B on homemac for VEGA generative path
- **Labels:** `phase2,vema,llm,benchmark,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `ready-for-dev` (queued)
- **Priority:** P0
- **Depends on:** none (VEMA stub path already landed)
- **Sentinel watch:** `sentinel-vega-qwen35-20261211`
- **Source:** Operator brief — Phase 2 LLM Selection & Benchmark (2026-12-11)

## Research
- Product decision: **Qwen 3.5 9B (`qwen3.5:9b`)** is the **primary generative candidate** (contextual + VEMA sanitize/JSON). Laya stays for fast local commands.
- Ollama local only; model id remains config (`[context] ollama_model` / `[vema] ollama_model`).
- Do **not** pull other models unless this benchmark proves 9B unfit and a smaller fallback is justified in the report.
- Docs: `docs/vema_protocol.md`, `docs/phase2_ollama.md`, `docs/phase2_temporal_context.md`.

## What's wrong / Why
We need real homemac numbers and bilingual quality before locking Qwen as the default generative layer.

## One-sentence diff
Benchmark Qwen 3.5 9B on homemac for VEGA generative path.

## Plan (010)
1. Ensure Ollama is up; `ollama pull qwen3.5:9b` only (this FEAT is the concrete reason to download).
2. Add `scripts/benchmark_qwen35.py` (or `docs/` + script under `scripts/`) that measures cold/warm latency, tok/s, and samples RSS/unified memory (with and without Always Listening enabled if safe).
3. Run bilingual fixtures: ES/EN comprehension, “what was I saying?” style summary from a synthetic buffer excerpt, hard_gap unrelated talk separation, concise replies, structured JSON `{title,prompt}` for VEMA-like requests, refusal/ambiguity without inventing facts.
4. Compare reasoning on vs off **if** the Ollama/Qwen API exposes it; otherwise document N/A.
5. Exercise `keep_alive` unload and note idle memory.
6. Write `docs/qwen35_9b_benchmark.md` with results, recommended Ollama config (`num_ctx`, `keep_alive`, etc.), integration concerns, and a clear **yes/no/conditional** recommendation for 9B as primary generative model.
7. If config defaults should move from `qwen2.5:3b` → `qwen3.5:9b`, do it only if the recommendation is positive or conditional-with-notes; keep keys configurable.

**Out of scope:** Live Maestro transport; Discord/HTTP VEMA; replacing Laya; promoting unrelated FEATs; downloading extra models without justification in the report.

## Acceptance Criteria
- [ ] Benchmark report `docs/qwen35_9b_benchmark.md` with latency, tok/s, memory, bilingual quality notes
- [ ] Script/commands reproducible on homemac
- [ ] `keep_alive` unload behavior documented
- [ ] Explicit recommendation on 9B suitability
- [ ] No hard-coded model string outside config.toml / docs
- [ ] Existing unittest suite still green (no flaky live-Ollama tests in CI path)

## Testing instructions (020)
1. Review `docs/qwen35_9b_benchmark.md` for complete metrics table + recommendation
2. `.venv/bin/python -m unittest tests.test_core tests.test_vema_sanitize tests.test_context_e2e -q` (offline)
3. Confirm only `qwen3.5:9b` was pulled (or justify any extra model in the report)
