# Phase 2B — Local Ollama (context replies)

Short install + run notes for the generative LLM used by temporal-context answers.
**Not** the Ollaya Laya decide service (`:11435`). Ollama listens on **`127.0.0.1:11434`**.

## Install (macOS)

Either:

```bash
brew install ollama
brew services start ollama
```

or install the [Ollama Mac app](https://ollama.com/download) and open it once so the local server starts.

Confirm:

```bash
curl -s http://127.0.0.1:11434/api/tags
```

## Pull a small model

Start with a 3B-class model (RAM-friendly next to Whisper Always Listening):

```bash
ollama pull qwen3.5:9b
# Legacy smaller default for light machines / experiments:
# ollama pull qwen2.5:3b
# alternative: ollama pull llama3.2:3b
```

List local tags:

```bash
ollama list
```

## VEGA config

In `config.toml` under `[context]`:

```toml
ollama_base_url = "http://127.0.0.1:11434"
ollama_model = "qwen3.5:9b"  # primary candidate; keep configurable
ollama_timeout_seconds = 60
```

Only **loopback** URLs are accepted by `context.ollama_client` (no cloud hosts).

## Python client

```python
from context.ollama_client import OllamaClient, health_check

h = health_check()          # never raises; ok=False if down / model missing
client = OllamaClient()
result = client.chat(
    [{"role": "user", "content": "Remind me briefly what I was saying."}],
    system="Be short. Use only the provided context.",
)
```

### Structured orchestration replies (FEAT 2503)

Qwen answers for the orchestration loop use a tiny JSON Schema
(`context/llm_response_schema.json`): statuses `complete` |
`need_more_context` | `insufficient_context`. Prefer
`chat_structured` so Ollama gets `format=<schema>` and VEGA re-validates
locally — garbage / empty answers / timeouts never become a panel success.

```python
from context.ollama_client import OllamaClient

r = OllamaClient().chat_structured(
    [{"role": "user", "content": "…"}],
    system="Reply with the VEGA LLM JSON contract only.",
)
# r.ok and r.response.status / r.response.answer
```

### Bounded orchestration (FEAT 2504 / 2507 / 2508)

Wake `llm` route calls `context.orchestrate.orchestrate_llm_query`: selective
history (general skips ambient; recall uses hybrid; time-target uses
`retrieve_near`; follow-up packs prior VEGA turns) → `chat_structured` with
assembled trusted system prompt `v2` (`identity` / `behavior` / `orchestration`
+ live capability facts via `load_trusted_system_prompt`) → on
`need_more_context` expand within `hard_gap` → hard cap **3** calls. Iteration 3
injects a trusted `FINAL ITERATION` instruction. Intermediate
`need_more_context` is never shown in the UI. Disabled/empty buffer → no
invented transcript (general knowledge still allowed). Never dispatches tools.
No `already_sent_to_llm` tracking — rebuild relevant context each call within
budgets. Details exposes `orch_prompt_version`.

```python
from context.orchestrate import orchestrate_llm_query

r = orchestrate_llm_query(buffer, "what was I saying?", client=OllamaClient())
# r.ok, r.text, r.iterations (<= 3)
```

Acceptance / metrics (FEAT 2506): offline `tests/test_orch_e2e.py` + checklist
`docs/phase2_orchestration_validation.md`. Optional live homemac probe:

```bash
.venv/bin/python scripts/orch_live_metrics.py
```

Optional one-shot smoke (Ollama must be running):

```bash
.venv/bin/python -c "
from context.ollama_client import OllamaClient
r = OllamaClient().generate('Say ping in one word.')
print(r.ok, r.text or r.reason)
"
```

## Safety / scope

- Always Listening must **not** call Ollama or poll health on the listen hot path.
  Wake router (`context/router.py`) calls Ollama only after a tool-first Laya miss
  on a narrow context allowlist (e.g. “what was I saying?”).
- No API keys, no cloud LLM endpoints for this path.
- MLX-LM remains a stretch fallback if latency fails — see `docs/phase2_sentinel_plan.md`.


## Model selection (2026-12-11)

- **Primary generative:** `qwen3.5:9b` for context reminders + VEMA sanitize/JSON
  (homemac benchmark: **conditional yes** — see `docs/qwen35_9b_benchmark.md`).
- Laya handles predefined macOS tools; Qwen only when generative work is needed.
- **Critical:** pass `think: false` (client default). Ollama’s model default is
  think-on and multiplies latency (~3 s vs ~0.3 s on a trivial prompt).
- Suggested: `num_ctx≈4096`, finite `keep_alive` (5–10m) or unload (`0`) so
  ~6.8 GB RSS is not pinned forever next to Always Listening.
- Reproduce: `.venv/bin/python scripts/benchmark_qwen35.py`
