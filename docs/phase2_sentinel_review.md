# Phase 2 — Sentinel architecture review (pre-promote)

**Date:** 2026-12-11  
**Watch:** `sentinel-vega-phase2-20261211`  
**Scope:** Critical review of hold FEATs 0001–0007. **No implementation. No promote. No dispatch.**

Redmine: `#8564`

---

## Verdict

| Item | Call |
|------|------|
| Overall Phase 2 hold pack | **Sound direction**, gaps below |
| Promote FEAT **0001** now? | **Not yet.** Amend hold ACs first (max size, thread-safety, segment contract). Then **yes**. |
| Promote 0002–0007? | **No.** Reorder privacy before listen wire; tighten retrieval / router / prompt isolation. |

---

## Answers to review questions

### 1. Temporal segmentation

**Plan intent:** dynamic segments via silence gap between **finals** (`segment_gap_seconds`, default 8s), not fixed calendar buckets for grouping.

**Assessment:** Correct for v1. Retrieval may still use a time neighborhood (`retrieve_near`) plus `retrieve_last_segments(k)` — that is fine and is not the same as rigid segmentation.

**Gaps:**
- Product doc still says “topic breaks — exact rules TBD”; FEATs only implement **gap-based** breaks. Lock wording: v1 = gap only; no topic model.
- 8s is a guess; make it config + document that Whisper VAD vs Apple endpoint will yield different gap statistics.
- Missing **hard conversation break**: e.g. gap ≥ `context.hard_gap_seconds` (suggest 120s) so retrieval does not casually glue two rooms/topics that happened to share a 30m retention window.

### 2. Context retrieval (no LLM per utterance)

**Plan:** FEAT 0003 pure functions; LLM only on wake context path (0005/0006).

**Assessment:** Yes — Always Listening must never call Ollama. Mixing risk is the weak spot: temporal proximity alone can pull unrelated talk from earlier in the retention window if gaps were short.

**Improvements before promote of 0003:**
- Default retrieve policy for “what was I saying?”: **last contiguous segment cluster**, walking back until `hard_gap` or `max_segments` / `max_prompt_chars`.
- AC: with older noise at 10:20 and focus at 10:30, prompt must exclude 10:20 when a hard gap exists.
- Still no embeddings in v1 (agree).

### 3. Privacy (opt-in, RAM, expire, clear)

**Plan:** `context.enabled` default **false**; RAM-only; retention expire; `clear()`.

**Assessment:** Opt-in can be enforced in 0002 **before** any append — good. RAM-only is a product promise (no intentional disk); macOS may still page process memory (disclose lightly in privacy copy).

**Gaps:**
- **Order weakness:** current graph wires listen (0002) **before** Settings UI (0004). Safe if default stays false, but consent UX is incomplete. **Reorder: 0004 after 0001, before 0002.**
- Turning **off** must **clear** the buffer immediately (missing explicit AC; put on 0004, enforce in buffer API).
- Disable Always Listening should not leave a stale buffer readable after re-enable without clear policy (recommend: clear on disable of context **or** Always Listening).
- Logs: keep FEAT AC “no fragment text at INFO”; also block `VEGA_LOG_TRANSCRIPTS` from becoming a silent archive of buffer dumps.

### 4. Recognition engines (Apple vs Whisper)

**Plan:** record **finals only**; shared hook in `listen/manager.py`; dedupe window 1.5s; exclusive mic.

**Assessment:** Compatible **event shape** is achievable because both already converge on manager finals. Not the same **segmentation behavior** (Apple partials+endpoint vs Whisper VAD chunking).

**Gaps in 0002 ACs:**
- Explicit: ignore `partial`; accept `final` / finalized `endpoint` once.
- Stamp `engine` on each fragment; wall-clock `ts` for retrieval (not only monotonic).
- On engine switch: no duplicate flush; optional new `segment_id` boundary.
- Unit tests with injected Apple-like rapid finals vs Whisper-like long finals.

### 5. Wake-word separation (context ≠ instructions)

**Plan:** wake still required for LLM/tools; router splits context vs Laya; no tools from buffer alone.

**Assessment:** Directionally right. Two hardening gaps:

1. **Router order:** prefer **Laya/tool intents first**, then narrow context **allowlist** (“what was I saying”, “qué estaba diciendo”, …). Context-first heuristics risk stealing `abre Chrome`.
2. **Prompt isolation:** buffered text is **untrusted data**. System prompt must say fragments are evidence only; never parse buffer into tool calls. AC on 0006/0007.

Also clarify 0002: recording wake utterances into the buffer is OK; actuation still uses stripped `command` only via existing path.

### 6. Resource usage

**Buffer:** text-only is light **if capped**. Missing: `max_fragments` and/or `max_chars` hard cap in **0001** (retention alone is not enough under dense speech).

**Ollama:** invoke only on context-route wake (0006). Do not health-poll in the listen hot path. Whisper model + Ollama 3B can pressure 16GB — keep risk note; start small model.

### 7. Implementation order (opt-in wire vs privacy UI)

**Current:** 0001 → 0002 → 0004  

**Recommended:**

```text
0001 buffer core
  ├─ 0003 retrieval          (parallel)
  ├─ 0005 ollama client      (parallel)
  └─ 0004 privacy settings   (depends 0001 only)
        └─ 0002 listen wire  (depends 0001 + 0004)
              └─ 0006 router (depends 0002 + 0003 + 0005)
                    └─ 0007 e2e (depends 0004 + 0006)
```

Rationale: Settings (and clear-on-disable) exist **before** any production recording path. Config default false alone is not enough for product consent.

---

## Missing requirements / risks to fold into hold FEATs

1. Hard size caps on buffer (0001).
2. Thread-safe buffer API (listen worker thread vs UI clear) (0001).
3. `hard_gap_seconds` + contiguous-cluster retrieve (0001 segment metadata + 0003).
4. Clear-on-disable (0004; API support in 0001 `clear`).
5. Reorder 0004 before 0002.
6. Tool-first then context allowlist (0006).
7. Prompt data-isolation AC (0006/0007).
8. Engine-switch / finals-only ACs (0002).
9. TTS still out of scope for 0007 (keep); confirm text-in-panel is enough.

---

## FEAT 0001 — promotion readiness

**Ready after hold-doc amendments:**
- AC: `max_fragments` / `max_chars` enforced
- AC: thread-safe append/expire/clear
- AC: segment_id increments on gap ≥ `segment_gap_seconds`
- AC: no disk; no INFO logging of fragment text
- Keep: no `listen/manager.py` changes in 0001

**Then:** promote **only** 0001. Leave 0002+ in hold until reorder + AC patches land.

---

## Non-changes (agree with current plan)

- No embeddings / vector DB in v1
- No raw audio retention by default
- No 2C Maestro in this watch
- Ollama-first for 2B; MLX-LM stretch
- Opt-in default **off**
