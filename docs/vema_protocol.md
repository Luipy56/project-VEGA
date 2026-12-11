# VEMA — VEGA ↔ Maestro protocol (draft)

**Status:** Draft / evolving. Implementation must treat fields as **versioned JSON**, not hard-coded prompts.  
**Date:** 2026-12-11  
**Redmine:** `#8564`

VEMA = **VE**GA–**MA**estro handoff. Phase **2C**. Local tools stay on Laya; unstructured “do this for me on the fleet / Discord / Redmine” goes through VEMA.

---

## Goals

1. VEGA turns a wake utterance (+ optional temporal context) into a **structured task** for Maestro.
2. Maestro accepts, runs (or queues), and can return **status / result** references.
3. Model choice (Ollama tag) and transport (HTTP / Discord / local socket) stay **config**, not code forks.

---

## Non-goals (v1)

- Replacing Maestro Discord `/ca` UX
- Streaming full agent transcripts into the menu bar
- Persisting Maestro memory inside VEGA’s RAM buffer

---

## Machine-readable schema

Canonical JSON Schema (Draft 2020-12): **`context/vema_schema.json`**.

- `$defs.envelope` — outer message
- `$defs.task_create_payload` — `kind: task.create` body (`title` + `prompt` required)
- Root `$ref` validates a full envelope; `task.create` payloads are constrained via `allOf`/`if`

Unit coverage: `tests/test_vema_schema.py`.

## Message envelope (proposed v0.1)

```json
{
  "vema": "0.1",
  "id": "uuid",
  "ts": "ISO-8601",
  "source": "vega",
  "kind": "task.create",
  "auth": { "device": "homemacs", "user": "local" },
  "payload": {}
}
```

### `kind` values (v0.1)

| kind | Direction | Purpose |
|------|-----------|---------|
| `task.create` | VEGA → Maestro | New work unit |
| `task.status` | either | Poll / push status |
| `task.cancel` | VEGA → Maestro | Best-effort cancel |
| `task.result` | Maestro → VEGA | Short result / pointer |
| `ping` | either | Health |

### `task.create` payload (proposed)

```json
{
  "title": "short human title",
  "prompt": "sanitized operator intent for Maestro",
  "context_excerpt": "optional temporal fragments (already retrieved, capped)",
  "locale": "es_ES",
  "priority": "normal",
  "dry_run": false,
  "hints": {
    "catalog_project": null,
    "hosts": [],
    "tags": ["vega", "voice"]
  }
}
```

**Sanitization rules (product):**

- Buffer / STT text is **untrusted data**.
- LLM (or later rules) produce `title` + `prompt`; never execute tools from raw buffer.
- Strip secrets patterns before send; never embed API keys.

---

## Transport (TBD — pick one for FEAT stub)

| Option | Pros | Cons |
|--------|------|------|
| A. Local HTTP on lu-zero (Maestro listens) | Clear request/response | Needs Maestro endpoint + auth |
| B. Discord thread_prompt / schedule | Reuses Maestro runtime | Latency, Discord coupling |
| C. File drop (OpenCloud / queue dir) | Simple | Polling, weaker ACK |

**Stub default for coding now:** in-process `MaestroClient` protocol with `StubMaestroClient` in `context/maestro_client.py` (schema-validates, RAM store, logs metadata only, returns `stub-…` ids). Config: `config.toml` `[vema]` with `enabled=false`, `transport=stub`. Real transport behind the same interface.

**Settings (UI):** Settings panel section **Maestro (VEMA)** — enable (default off), dry-run, Ollama sanitize model text field, read-only transport label (`stub`). Persists via `context/config_io.update_vema_toml` into `[vema]`; live `CommandService` reads `config.raw["vema"]` and invalidates lazy clients on change. EN/ES copy in `ui_assets`.

---

## LLM role (2B reuse)

- **Decide “is this a Maestro task?”** — narrow EN/ES allowlist in `context/router.py` (`is_vema_query` / `answer_vema_query`): phrases like “ask Maestro…”, “dile a Maestro…”, “delega a Maestro…”. Tool-first: only after Laya miss. If `[vema] enabled`, sanitize → `MaestroClient.create_task` → short UI text with task id; disabled → clear refusal. Respects `dry_run` on the payload. Never runs local tools from buffer text.
- **Sanitize + structure** — `context/vema_sanitize.py` calls local `OllamaClient` with a strict system prompt; output is JSON `{title, prompt}` only. Wake / buffer text is treated as untrusted data; failures do **not** fall back to copying raw STT into `prompt`.
- **Model id** — primary generative: Ollama `qwen3.5:9b` (Qwen 3.5 9B) for VEMA sanitize, confirmed **conditional yes** on homemac (`docs/qwen35_9b_benchmark.md`). Set via `config.toml` `[vema] ollama_model` (empty → `[context] ollama_model`). Client sends `think=false` by default. Do not hard-code the model name outside config / docs / `DEFAULT_MODEL` fallback.
- Unit coverage: `tests/test_vema_sanitize.py` (mocked HTTP); `tests/test_vema_router.py` (classification + stub handoff).
- Offline e2e: `tests/test_vema_e2e.py` (mocked Ollama JSON → stub task id in UI result text). Manual checklist: [`docs/vema_validation.md`](vema_validation.md). **Live Maestro transport is a later FEAT** after the open decisions below.

---

## Open decisions (human)

1. Transport A/B/C for v1.
2. Auth between homemac and lu-zero.
3. Which Ollama model wins for sanitize/structure on Apple Silicon.
4. Whether VEGA shows Maestro results in-panel only or also speaks TTS.

Until decided: implement **interfaces + stub + config knobs + docs**.
