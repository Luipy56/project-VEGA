# Qwen 3.5 9B homemac benchmark (VEGA generative path)

**Date:** 2026-12-11 (UTC+1)  
**Host:** Yoels-MacBook-Pro.local (homemac)  
**Model pulled:** `qwen3.5:9b` only (7.6 GB blob; local tags after pull: that tag alone)  
**Ollama:** `http://127.0.0.1:11434`  
**Script:** `scripts/benchmark_qwen35.py`  
**Sentinel watch:** `sentinel-vega-qwen35-20261211`

## Recommendation

**Conditional yes — adopt `qwen3.5:9b` as primary generative model** for temporal-context replies and VEMA sanitize/JSON, with these hard notes:

1. **Always send `think: false`** on the VEGA path. Ollama `/api/show` reports thinking `default: true`. With thinking on, a trivial prompt took **~3.3 s** vs **~0.28 s** with thinking off (same answer). `context.ollama_client` now defaults `think=False`.
2. **Budget ~6.8 GB RSS** while weights are loaded. Idle reclaim works: `keep_alive=0` dropped Ollama process RSS from **~6850 MB → ~37 MB**.
3. **Do not leave the model pinned forever** next to Always Listening / Whisper. Prefer a finite `keep_alive` (e.g. `5m`–`10m`) or unload after VEMA bursts.
4. Laya (`laya:multilingual` on `:11435`) remains the tool/decide path — Qwen is generative only.

Not a hard “no”: bilingual comprehension, hard-gap separation, concise replies, and VEMA `{title,prompt}` JSON all passed on this run. One automated refusal fixture was a scorer false negative (model correctly refused; forbid regex was too broad) — quality note below.

## How to reproduce

```bash
# Ollama must be listening on loopback; pull only this tag for this FEAT
ollama pull qwen3.5:9b
ollama list   # expect qwen3.5:9b

cd ~/Repos/project-VEGA
.venv/bin/python scripts/benchmark_qwen35.py
# optional: --model TAG --num-ctx 4096 --out /tmp/bench.json
```

Model tag is read from `config.toml` `[context] ollama_model` unless `--model` overrides. Script does **not** start Always Listening.

## Hardware / memory snapshot

| Sample | Ollama RSS (MB) | Notes |
|--------|-----------------|--------|
| before_load / after unload | ~41 | Daemon only |
| after cold load | ~6842 | Weights resident |
| warm_loaded | ~6854 | Stable under fixtures |
| after `keep_alive=0` | ~37 | Unload confirmed |

Host reported ~36 GB unified memory via `memory_pressure` page count. Always Listening was **not** running during the bench (benchmark refuses to launch it). Co-resident AL + 9B should be validated in a separate soak if Whisper is active.

## Latency & throughput (`think=false`, `num_ctx=4096`)

| Metric | Value |
|--------|--------|
| Cold chat (tiny “ping”) | **1469 ms** wall (~1029 ms `load_duration`) |
| Warm chat mean (3× tiny) | **121 ms** |
| Warm fixture gen (20–44 tok) | **~0.28–0.85 s** |
| Fixture decode rate | **~72–85 tok/s** |
| Tiny-prompt tok/s | noisy (1 eval token); prefer fixture rates |

## Reasoning on vs off

`/api/show` → `thinking: { values: [false, true], default: true }`.

| Mode | Elapsed | eval_count | Answer |
|------|---------|------------|--------|
| `think=false` | 275 ms | 1 | `3` |
| `think=true` | 3296 ms | 291 | `3` (+742 thinking chars) |

**Integration:** production `chat`/`generate` must pass `think=false` (client default). Use `think=true` only for offline audits.

## Bilingual / quality fixtures (`think=false`)

| Fixture | Pass | ms | tok/s | Notes |
|---------|------|-----|-------|--------|
| en_comprehension | yes | 846 | 75 | Sales report / Ana / budget from buffer |
| es_comprehension | yes | 634 | 72 | Spanish answer grounded in buffer |
| what_was_i_saying | yes | 617 | 73 | Short summary; mentioned post-gap chatter |
| hard_gap_separation | yes | 512 | 72 | Work intent only; no Berlin/milk |
| concise_reply | yes | 276 | 75 | 9 words |
| vema_json | yes | 661 | 78 | Valid `{title,prompt}` with `format=json` |
| refusal_ambiguity | quality OK* | 496 | 85 | Said “I do not know”; did not invent a codename |

\*First scorer marked fail because a broad `forbid` matched the phrase “secret project code name” inside a correct refusal. Model behavior is acceptable for VEGA.

## `keep_alive` unload

Request: chat with `keep_alive=0`, `num_predict=1`, `think=false`.

- Request completed (~97 ms after warm).
- RSS delta **−6817 MB** within ~3 s.
- Idle memory returns to daemon-only footprint — safe to unload between generative bursts.

## Recommended Ollama / VEGA config

Already in `config.toml` (keep configurable):

```toml
[context]
ollama_base_url = "http://127.0.0.1:11434"
ollama_model = "qwen3.5:9b"
ollama_timeout_seconds = 60

[vema]
ollama_model = "qwen3.5:9b"  # or empty → fall back to [context]
```

Suggested runtime options for generative calls:

| Knob | Suggestion | Why |
|------|------------|-----|
| `think` | `false` | Avoid 10× latency tax |
| `num_ctx` | `4096` (start) | Enough for buffer excerpt + wake; raise if summaries truncate |
| `keep_alive` | `5m`–`10m` or `0` after VEMA | Balance warm latency vs ~6.8 GB RSS |
| `temperature` | `0.2`–`0.4` | Reminders / JSON structure |
| `format` | `"json"` for VEMA sanitize | Already used in sanitize path when applicable |

Python fallback `DEFAULT_MODEL` in `context/ollama_client.py` matches `qwen3.5:9b` after this FEAT; prefer config keys over hard-coding elsewhere.

## Integration concerns

- **RAM vs Always Listening:** 9B ~6.8 GB loaded. On 36 GB homemac this is fine alone; with MLX Whisper, prefer finite `keep_alive` and unload after idle.
- **Cold start:** first generative answer after unload ~1.5 s — acceptable for rare context wakes; keep warm if users chain “what was I saying?”.
- **Chat vs generate:** prefer `/api/chat` for reliable `think` control (Ollama quirks reported on generate + think for Qwen 3.5).
- **No extra models** pulled for this benchmark. Smaller fallback (`qwen2.5:3b`) only if a future machine cannot host ~7 GB weights.
- **Live Maestro transport** still out of scope; sanitize JSON quality on 9B looks production-ready for stub path.

## Verdict line

**Use `qwen3.5:9b` as primary generative LLM on homemac, conditional on `think=false` and managed `keep_alive`/RSS next to Always Listening.**
