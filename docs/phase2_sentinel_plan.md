# Phase 2 — Sentinel research & FEAT plan

**Role:** Sentinel (outside autoagents `0xx`).  
**Date:** 2026-12-11  
**Watch set:** `sentinel-vega-phase2-20261211`  
**Status:** FEATs in hold. Architecture review `docs/phase2_sentinel_review.md` (2026-12-11). **Not** promoted. **Do not implement / dispatch** until operator approval per FEAT.

Redmine: `#8564` · Repo plan: `docs/phase2_temporal_context.md` (updated).

---

## Codebase findings (Phase 1 hooks)

| Component | Path | Relevance |
|-----------|------|-----------|
| Wake gate | `listen/wake.py` `extract_command` | Actuation only; finals without wake return early |
| Always Listening | `listen/manager.py` | On `final`/`endpoint`: sets `last_text`, then wake check; **non-wake returns without buffering** (~L450–474) |
| Engines | `apple_listener.py`, `whisper_listener.py` + VAD | Interchangeable; exclusive mic — buffer must sit **after** shared finals |
| Decide / tools | `decision.py`, `intents.json`, `tools.py` | Fast path for `VEGA, open Chrome` — must stay first for tool intents |
| UI | `ui.py` / `ui_assets` | Settings already holds Always Listening; privacy toggles belong here |
| Logs | `listen/logging_util.py` | Must not dump buffer text unless explicit debug flag |

**Integration point (recommended):** after a non-empty finalized transcript is known, **before** the early-return on non-wake — call `context_buffer.record(...)` when opt-in is on. Wake path unchanged for tool commands; context queries branch after wake strips command text.

---

## Research — local generative LLM (2B)

| Option | Pros | Cons | Verdict |
|--------|------|------|---------|
| **Ollama** (HTTP `:11434`) | Matches product brief preference; simple app integration; model pull UX | On Apple Silicon often slower / heavier RAM than MLX for same class; **not installed** on homemac today | **Default for 2B v1** (ergonomics + brief). FEAT installs + healthcheck |
| **MLX-LM** | Often faster tokens / less RAM on Mac ([local LLM macOS comparison](https://slavadubrov.com/blog/2025/05/10/local-llms-on-macos/), community benches) | Python coupling; no Ollama-like service unless wrapped | **Fallback / stretch** if Ollama latency fails AC |
| Ollaya `laya:*` | Already local | Typed decisions only — **not** generative chat | Keep for tools only |
| Cloud LLM | — | Violates local/privacy principles | **Out of scope** |

**Model suggestion (start small):** e.g. `qwen2.5:3b` or `llama3.2:3b` via Ollama for short reminders; validate latency on homemac in FEAT 0005/0007.

References:
- https://slavadubrov.com/blog/2025/05/10/local-llms-on-macos/
- https://arxiv.org/abs/2511.05502 (Apple Silicon runtime comparison)
- https://ollaya.dev/library/laya (decide ≠ generate)

---

## Architecture decisions (locked for FEAT authors)

1. **RAM-only** rolling buffer; default retention **30 minutes**; survive process only (no disk by default).
2. **Opt-in** setting `context.enabled` (default **false**).
3. **No raw audio** in buffer — text (+ timestamps, engine, segment id) only.
4. **No embeddings / vector DB** in 2A–2B v1 — temporal windows + last-K segments.
5. **Segmentation v1:** new segment after silence gap ≥ `context.segment_gap_seconds` (default 8s) between **finals**. Retrieval also respects `hard_gap_seconds` (default 120s). No topic model in v1.
6. **Dedupe:** ignore finals with same normalized text within `context.dedupe_seconds` (default 1.5s); ignore empty; tolerate Apple partials by recording **finals only**.
7. **Wake still required** for any LLM call or tool run.
8. **Router:** after wake, **Laya/tool intents first**; only then a narrow context allowlist may retrieve + Ollama. Buffer text is prompt **data**, never executable instructions.
9. **2C Maestro** deferred — document only; no FEAT in active/hold drain until protocol brief.
10. Preserve recovery, engine switch, Liquid Glass compactness.

### Suggested module layout

```text
context/
  __init__.py
  buffer.py      # TemporalBuffer
  retrieve.py    # window / last segments
  router.py      # context-query detection
  ollama_client.py
listen/manager.py   # record finals when enabled
config.toml [context]
ui_assets / Settings  # privacy controls
```

---

## FEAT order (`agents/tasks/hold/phase2/`) — amended 2026-12-11

| # | File | Depends | Slice |
|---|------|---------|-------|
| 1 | `FEAT-0-20261211-0001-context-buffer-core.md` | — | Buffer + caps + thread-safe expire/clear |
| 2 | `FEAT-0-20261211-0004-context-privacy-settings.md` | 0001 | Settings UI + clear-on-disable + EN/ES copy |
| 3 | `FEAT-0-20261211-0003-temporal-retrieval.md` | 0001 | Time / cluster retrieve (no LLM) |
| 4 | `FEAT-0-20261211-0005-ollama-local-client.md` | — | Install docs + client + health |
| 5 | `FEAT-0-20261211-0002-listen-buffer-wire.md` | 0001, 0004 | Opt-in wire from Always Listening finals |
| 6 | `FEAT-0-20261211-0006-context-wake-router.md` | 0002, 0003, 0005 | Tool-first, then context allowlist + Ollama |
| 7 | `FEAT-0-20261211-0007-what-was-i-saying-e2e.md` | 0004, 0006 | End-to-end reminder path |

Promote **one at a time** into `agents/tasks/` after operator approval. See review for 0001 gate.

---

## Risks / blockers

| Item | Notes |
|------|-------|
| homemac **keychain locked** / **gh token invalid** | AutoAgents cannot run cursor/`gh` until fixed (separate ops issue) |
| Ollama not installed | 0005 includes install; until then 2B blocked |
| Multi-party conversations | Privacy copy must warn; opt-in mandatory |
| Whisper model RAM + Ollama RAM | Risk of pressure on 16GB machines — start with 3B-class model |
| False context queries | Router must not steal `abre Chrome` from Laya |

## Unresolved (need human only if they disagree with defaults above)

1. Confirm default **opt-in off**.
2. Confirm Ollama-first vs force MLX-LM for v1.
3. Whether spoken TTS reply is required in 0007 or text-in-UI is enough (Sentinel default: **text in result panel** first).

---

## Non-goals for this watch set

- Persistent memory / RAG days-long
- Cloud STT/LLM
- 2C Maestro protocol implementation
- Expanding Laya intent catalogue beyond context-query routing needs
