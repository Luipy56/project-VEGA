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

**Stub default for coding now:** in-process `MaestroClient` protocol with `StubMaestroClient` (logs + returns fake id). Real transport behind the same interface.

---

## LLM role (2B reuse)

- **Decide “is this a Maestro task?”** — allowlist / router (can start heuristic; LLM optional).
- **Sanitize + structure** — Ollama (or later MLX) fills `title`/`prompt` JSON.
- **Model id** — `config.toml` `[vema] ollama_model = "..."`; evaluate models separately; do not bake a winner into FEAT code.

---

## Open decisions (human)

1. Transport A/B/C for v1.
2. Auth between homemac and lu-zero.
3. Which Ollama model wins for sanitize/structure on Apple Silicon.
4. Whether VEGA shows Maestro results in-panel only or also speaks TTS.

Until decided: implement **interfaces + stub + config knobs + docs**.
