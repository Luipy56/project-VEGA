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
