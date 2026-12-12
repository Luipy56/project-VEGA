# Phase 2 — Temporal Context Engine (planned)

**Status:** Sentinel plan + FEATs filed. **FEAT 0001** (TemporalBuffer), **FEAT 0004** (Settings privacy), **FEAT 0003** (`context/retrieve.py`), **FEAT 0005** (`context/ollama_client.py` + `docs/phase2_ollama.md`), **FEAT 0002** (listen finals → buffer wire), **FEAT 0006** (`context/router.py` tool-first → allowlist + Ollama), and **FEAT 0007** (e2e synthetic reminder + `docs/phase2_validation.md`) are in-tree. See `docs/phase2_sentinel_plan.md` and `agents/tasks/`.

**Ticket:** Redmine `#8564`  
**Source brief:** Discord attach (2026-12-11) — Phase 2 Temporal Context Engine  
**Constraint:** Preserve current Always Listening (Phase 1.1). Do not treat this document as a license to change `listen/`, wake gating, or tools until a separate implementation brief lands.

---

## Implemented today (Phase 1.x) vs planned (Phase 2)

| Area | Implemented now | Phase 2 (planned) |
|------|-----------------|-------------------|
| Always Listening | Apple Speech helper and/or MLX Whisper+VAD; one mic owner | Same engines feed a context buffer **without** requiring wake for retention |
| Wake word `VEGA` | Required to extract a command and run decide/tools | Still **required** to answer or act; **not** required to temporarily remember |
| Non-wake speech | Heard for UX / discarded for command path | Kept in a short-lived rolling buffer |
| Memory | None beyond live UI / logs (optional JSONL diagnostics) | RAM rolling context only — **not** Maestro persistent memory |
| LLM for chat | Ollaya Laya = typed decisions only (no free text) | Local generative LLM only when wake asks for interpretation |
| Maestro | Out of band (operator / autoagents) | Phase **2C** only: structured handoff of tasks |

If a feature is not in the left column, assume it is **not** shipping yet.

---

## Concept

VEGA listens continuously. Today, transcriptions without the wake word do not drive commands (wake gate in `listen/wake.py`).

Phase 2 keeps wake as the **actuation** gate, but adds a **temporal context buffer**: recent spoken fragments stay available for a short window so wake requests can refer to “what I was saying” without scanning a permanent archive.

Example (from the product brief):

1. 10:20 — unrelated talk (buffered, then aged out).
2. 10:30 — important explanation (buffered).
3. 10:31 — “I've lost my train of thought.”
4. 10:31:30 — “VEGA, what was I saying?”  
   → wake fires → retrieve ~10:30–10:31 neighborhood → local LLM short reminder.

This is **short-lived conversational context**, not a knowledge base.

---

## Proposed architecture

```text
  mic → Always Listening engine (existing)
          │
          ├─ all finalized utterances → Temporal Context Buffer (RAM)
          │         • timestamp
          │         • text
          │         • engine / locale metadata
          │         • session segment id
          │
          └─ wake match? ──yes──► command path (existing decide/tools)
                                  │
                                  └─ optional: Context Retriever
                                         │
                                         └─ local LLM (2B) only if needed
```

### Design principles

1. **Continuous local transcription** using existing Apple / Whisper listeners.
2. **Lightweight buffer**: timestamped fragments, dynamic session segmentation.
3. **Retrieval v1**: time proximity / segment windows — **no embeddings** required for 2A.
4. **Local LLM**: invoke only when the wake request needs interpretation or wording (2B).
5. **Wake mandatory** for processing requests and any side effects.
6. **No persistent memory system** and **no cloud** for context storage or inference in this phase.
7. **Default retention proposal:** ~30 minutes rolling, configurable, auto-expire, manual clear.

---

## Roadmap

### 2A — Temporal Context Engine (first implementation slice)

- Timestamped transcription fragments from Always Listening finals.
- Dynamic session segmentation v1: silence gaps between finals (segment_gap_seconds); hard gap for retrieval (hard_gap_seconds). No topic model in v1.
- Rolling retention, expiration, manual clear.
- Retrieval by temporal proximity (and maybe “last N segments”).
- Privacy UI/settings: opt-in or explicit disclosure that non-wake audio text is retained briefly.
- **Out of scope for 2A:** generative answers, Maestro, embeddings.

### 2B — Context-Aware LLM

- Map wake requests that need context (“what was I saying?”, “summarize that”) to a prompt built from retrieved fragments.
- Summarize / resolve references / short natural replies.
- Keep tool execution on the existing Laya → tools path unless a new intent family is explicitly approved later.
- Local model choice TBD (must run on homemac Apple Silicon; separate from Laya decide).

### 2C — Maestro Integration (VEMA)

- Draft contract: [`docs/vema_protocol.md`](vema_protocol.md) + JSON Schema [`context/vema_schema.json`](../context/vema_schema.json).
- Stub client: `context/maestro_client.py`. Sanitize/structure: `context/vema_sanitize.py` (Ollama JSON `{title, prompt}`; model from `[vema] ollama_model`).
- Wake router VEMA branch: after Laya miss, EN/ES Maestro allowlist → sanitize → stub `create_task` (`context/router.py`); opt-in `[vema] enabled`.
- FEAT 2501: Laya top-level routes are binary (`local_tool` / `llm` / `unknown`); reminder phrasing no longer gets a separate Laya `llm_context` route — hybrid retrieve returns via orchestration (2502/2504). See `docs/laya_intent_router.md`.
- FEAT 2502: `retrieve_hybrid_initial` grows toward ~3200 chars (cap 5600) with min 5 fragments inside `hard_gap`; `[context]` knobs + `answer_context_query` wired.
- FEAT 2504: `orchestrate_llm_query` (≤3 structured calls) + `retrieve_expand`; wake `llm` path uses hybrid pack when buffer enabled.
- FEAT 2507: three-layer prompt (instructions / historical / current); selective history; RAM prior-VEGA turns cleared with context clear.
- FEAT 2506: orchestration acceptance e2e (`tests/test_orch_e2e.py`) + [`docs/phase2_orchestration_validation.md`](phase2_orchestration_validation.md); optional `scripts/orch_live_metrics.py`.
- Settings UI: **Maestro (VEMA)** section (enable, dry-run, model field, transport display); persists `[vema]` via `config_io`.
- Stub wiring FEATs 2101-2106 (AutoAgents). Offline e2e + checklist: `tests/test_vema_e2e.py`, [`docs/vema_validation.md`](vema_validation.md). Live transport + model choice remain open (later FEAT).
- Turn contextual requests into structured tasks for Maestro; keep lightweight local references only.

---

## Privacy implications (must be explicit before 2A ships)

| Topic | Consideration |
|-------|----------------|
| Non-wake retention | Conversations are stored as text for minutes without saying “VEGA”. Users must be told and able to disable. |
| Default | Prefer **off** or **on with clear Settings copy** until product decides; do not silently enable. |
| Storage | RAM-only for v1; no disk spill unless a later brief requires encrypted local spill with the same retention. |
| Logs | Do not write buffer contents to `logs/` by default; existing `VEGA_LOG_TRANSCRIPTS` must not become a backdoor archive. |
| Clear | Menu / Settings: “Clear context now” clears buffer **and** derived orchestration state (prior VEGA turns); auto-clear on quit optional. |
| TCC | Mic + Speech permissions already required; retention is an additional product promise, not a new OS permission. |
| Multi-user | Single Mac user assumed; no cross-account buffer. |

---

## Dependencies

| Dependency | Role | Notes |
|------------|------|-------|
| Existing Always Listening | Source of transcripts | Must not regress wake/command path |
| `listen/wake.py` | Actuation gate | Keep semantics; buffer sits **beside** wake, not inside “discard” |
| Ollaya Laya | Command classify (unchanged for 2A) | Not a chat model |
| Local generative LLM (2B) | Phrasing / summary / VEMA sanitize | Ollama HTTP `:11434` — **candidate** `qwen3.5:9b`; MLX-LM stretch |
| Maestro (2C) | Task delegation | External; draft contract `docs/vema_protocol.md` + `context/vema_schema.json` |
| UI Settings | Privacy toggles, retention minutes, clear | Docs-only until implement brief |

---

## Architectural considerations

1. **Pipeline split:** “emit transcript to buffer” vs “wake → command”. Avoid coupling buffer writes to decide latency.
2. **Segmentation:** silence thresholds may differ from VAD end-of-utterance; document chosen gap (e.g. 5–15s) in the implement brief.
3. **PII / sensitive speech:** buffer will hold whatever was said; retention window is the main control.
4. **Engine switch:** Apple ↔ Whisper must not leak or duplicate segments incorrectly; exclusive mic ownership stays.
5. **Resource use:** Whisper Always Listening already keeps a model warm; buffer itself should be tiny (text only).
6. **Eval:** need fixtures for “wake + what was I saying?” with synthetic timeline — separate from Laya intent eval.
7. **autoagents:** future FEATs should mark Phase 2A/2B/2C explicitly so the factory does not invent persistence.

---

## Unresolved design decisions

Recorded for the upcoming implementation brief — **not** decided here:

1. Default: context buffer **on** or **off**?
2. Exact retention default (30 min?) and max cap.
3. Segmentation algorithm (silence-only vs punctuation/heuristics).
4. Retrieval: pure time window vs “last K characters” vs hybrid before any embeddings.
5. Which wake phrasings enter 2B vs stay on Laya tools (`chrome_open`, etc.).
6. Local LLM product/version for 2B; offline requirement strength.
7. Whether buffer survives app restart (proposal: **no** for 2A).
8. Whether Always Listening UI should show a “context armed” indicator.
9. Maestro 2C transport (CLI, HTTP local, Discord, Redmine) — deferred.
10. Legal/copy review for Settings privacy text (EN/ES).

---

## Non-goals (Phase 2 as written)

- Permanent memory / second brain / RAG over days.
- Cloud STT or cloud LLM for this path.
- Recording raw audio to disk for context.
- Replacing Laya for ordinary “VEGA, open Chrome” commands.
- Changing wake-word matching rules except to keep actuation gated.

---

## Documentation index

| Doc | Role |
|-----|------|
| This file | Phase 2 product plan |
| `docs/phase2_sentinel_plan.md` | Sentinel decisions + FEAT index |
| `docs/phase2_sentinel_review.md` | Pre-promote architecture review |
| `docs/phase2_ollama.md` | Local Ollama install + client (2B) |
| `docs/phase2_validation.md` | E2E automated + manual reminder checklist |
| `docs/vema_protocol.md` | VEMA (2C) envelope / kinds / sanitize draft |
| `docs/vema_validation.md` | VEMA stub e2e automated + manual checklist |
| `context/vema_schema.json` | VEMA 0.1 JSON Schema stub |
| `agents/tasks/hold/phase2/` | Hold FEATs (not promoted) |
| `docs/stability_audit.md` | Always Listening as implemented |
| `docs/laya_improvement.md` | Decision quality (Phase 1) |
| `docs/agent-loop.md` | autoagents factory |
| `AGENTS.md` | Agent rules; points here for Phase 2 |

---

## Next step

Sentinel FEATs are in `agents/tasks/hold/phase2/`. **Do not promote or implement** until operator review. Then promote **one** FEAT at a time into `agents/tasks/`.
