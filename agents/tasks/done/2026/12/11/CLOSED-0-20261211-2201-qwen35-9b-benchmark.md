---
## Closing summary (TOP)

- **What happened:** Qwen 3.5 9B was benchmarked on homemac as the Phase 2 generative candidate for VEGA (contextual + VEMA).
- **What was done:** Added `scripts/benchmark_qwen35.py` and `docs/qwen35_9b_benchmark.md`; set `DEFAULT_MODEL` to `qwen3.5:9b` and wired `think=false` into `context/ollama_client.py`; version bump to `0.0.35`.
- **What was tested:** Tester PASS — offline 44 unittests OK; sole Ollama tag `qwen3.5:9b`; config tags configurable; live chat smoke with `think=false` (~188 ms); report recommendation **conditional yes**.
- **Why closed:** All acceptance criteria passed with clear conditional recommendation (`think=false`, managed `keep_alive`).
- **Closed at (UTC):** 2026-12-11 18:16
---

# FEAT-0-20261211-2201-qwen35-9b-benchmark

## GitHub Issue
- **Number:** 0
- **Title:** Benchmark Qwen 3.5 9B on homemac for VEGA generative path
- **Labels:** `phase2,vema,llm,benchmark,sentinel`
- **Created:** 2026-12-11
- **Note:** GitHub issue #0 does not resolve (`gh issue view 0` fails); labels/comments skipped.

## Meta
- **Status:** `closed` (tester PASS)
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
- [x] Benchmark report `docs/qwen35_9b_benchmark.md` with latency, tok/s, memory, bilingual quality notes
- [x] Script/commands reproducible on homemac
- [x] `keep_alive` unload behavior documented
- [x] Explicit recommendation on 9B suitability (**conditional yes**)
- [x] No hard-coded model string outside config.toml / docs (`DEFAULT_MODEL` fallback only)
- [x] Existing unittest suite still green (no flaky live-Ollama tests in CI path)

## Implementation notes (010)
- Pulled **only** `qwen3.5:9b` (7.6 GB).
- Added `scripts/benchmark_qwen35.py`; report `docs/qwen35_9b_benchmark.md`.
- Homemac: cold ~1.5 s, warm tiny ~121 ms, fixture ~72–85 tok/s; loaded RSS ~6.8 GB; `keep_alive=0` reclaim ~−6.8 GB.
- Thinking default true in Ollama; `think=false` required — wired into `context/ollama_client.py` (`DEFAULT_THINK=False`).
- `DEFAULT_MODEL` → `qwen3.5:9b` (config already had both `[context]` / `[vema]` tags).
- Always Listening not launched during bench (none running); documented.
- Version bump `0.0.34` → `0.0.35`.

## Testing instructions (020)
1. Review `docs/qwen35_9b_benchmark.md` for complete metrics table + **conditional yes** recommendation (`think=false`, managed `keep_alive`).
2. `.venv/bin/python -m unittest tests.test_core tests.test_vema_sanitize tests.test_context_e2e tests.test_ollama_client -q` (offline) — expect OK; chat body includes `think: false`.
3. Confirm only `qwen3.5:9b` was pulled: `ollama list` (or justify any extra model in the report) — coder observed sole tag after pull.
4. Optional live re-run: `.venv/bin/python scripts/benchmark_qwen35.py` (Ollama up; several seconds–tens of seconds).
5. Confirm `config.toml` `[context]`/`[vema]` `ollama_model` remain configurable `qwen3.5:9b`.

## Test report

1. **Date/time (UTC):** start 2026-12-11 18:16:12 UTC — end 2026-12-11 18:16:24 UTC. Log window: same (local Mac; no Docker).
2. **Environment:** branch `main` (synced via `./scripts/git-sync-development.sh`); local macOS venv `.venv`; Ollama `http://127.0.0.1:11434`; no compose / no `BASE_URL`.
3. **What was tested:** Benchmark doc completeness + recommendation; offline unittests (`test_core`, `test_vema_sanitize`, `test_context_e2e`, `test_ollama_client`); `ollama list` sole tag; config `[context]`/`[vema]` model tags; live chat smoke with `think=false` (optional, short).
4. **Results:**
   - Benchmark report metrics + **conditional yes** — **PASS** — `docs/qwen35_9b_benchmark.md` has latency/tok/s/RSS/`keep_alive` tables and verdict line requiring `think=false` + managed keep_alive.
   - Offline unittests green + chat body `think: false` — **PASS** — 44 tests OK in 0.006s; `tests/test_ollama_client.py:173` asserts `think is False`; `DEFAULT_THINK=False`, `DEFAULT_MODEL=qwen3.5:9b`.
   - Only `qwen3.5:9b` pulled — **PASS** — `ollama list` shows sole tag `qwen3.5:9b` (7.6 GB).
   - Config remains configurable `qwen3.5:9b` — **PASS** — `config.toml` `[context]`/`[vema]` both `ollama_model = "qwen3.5:9b"`; Python hard-code limited to `DEFAULT_MODEL` fallback (+ docs/tests).
   - Live Ollama smoke (`think=false`) — **PASS** — `/api/chat` reply `3`, `eval_count=1`, ~188 ms total; unload via `keep_alive=0`.
5. **Overall:** **PASS**
6. **Product owner feedback:** Homemac evidence supports adopting Qwen 3.5 9B as the generative default with the stated conditions. Client/config wiring matches the report; no extra models on disk. GitHub issue #0 unavailable — labels/comments skipped.
7. **URLs tested:** N/A — no browser
8. **Relevant log excerpts:**
```
ollama list → qwen3.5:9b only (7.6 GB)
unittest → Ran 44 tests in 0.006s OK
DEFAULT_THINK=False DEFAULT_MODEL=qwen3.5:9b
live chat think=false → content='3' eval_count=1 total_ms≈188
```
