# VEGA 0.0.103 — Experimental DOOM VEGA RVC TTS (English only)

Opt-in voice conversion behind `[tts_rvc]`. Default TTS remains macOS `say`.
Spanish always uses native `say` (no RVC). Failures fall back to `say` once (no double audio).

## Branch / worktree

- Branch: `wt/rvc-0.0.103`
- Isolated worktree (do not merge into a dirty `main` checkout until GUI/Companion safety is verified).
- Weights + MLX runtime stay under `~/Library/Caches/vega-voice-lab/` (not in git).

## Enable (homemac)

1. Ensure Voice Lab cache exists (model + `rvc-mlx-realtime` from 0.0.97).
2. In this worktree `config.toml`:

```toml
[tts]
enabled = true

[tts_rvc]
enabled = true
# optional tuning (defaults shown)
# voice_en_source = "Daniel"
# pitch = 0
# index_rate = 0.5
# protect = 0.5
# filter_radius = 3
# f0_method = "rmvpe"
# fp16 = true
# keep_warm = true
```

3. Or one-shot env (overrides TOML):

```bash
VEGA_TTS=1 VEGA_TTS_RVC=1 ./scripts/smoke_ui_launch.sh
# or for the app:
VEGA_TTS=1 VEGA_TTS_RVC=1 python main.py
```

4. Disable: `enabled = false` or `VEGA_TTS_RVC=0`.

## Behavior

| Language | Path |
|----------|------|
| English | `say` → WAV → warm RVC MLX → `afplay` |
| Spanish | native macOS `say` only |
| RVC error | single `say` fallback (no RVC audio played) |

- RVC loads lazily via a warm subprocess (`scripts/rvc_warm_worker.py` in the Voice Lab MLX `.venv`), driven from the SpeechQueue worker thread (not the Aqua UI thread).
- One process-wide warm `RvcEngineHolder` (one MLX worker process).
- Incremental speech, cancel, and self-listening gate unchanged.

## Tuning WAVs

Generated under `~/Library/Caches/vega-voice-lab/samples/tuning_103/`:

| File | Intent |
|------|--------|
| `en_medium_rvc_A_baseline_approved.wav` | Voice Lab defaults (`index_rate=0.5`, `protect=0.5`) |
| `en_medium_rvc_B_less_robotic.wav` | More index blend (`0.70`), lower protect (`0.33`) |
| `en_medium_rvc_C_conservative.wav` | Less index (`0.40`), stronger F0 filter (`5`) |

Regenerate:

```bash
cd ~/Repos/project-VEGA-wt-rvc-103
source ../project-VEGA/.venv/bin/activate   # or worktree .venv
python scripts/gen_en_tuning_samples.py
```

## Benchmarks

```bash
python scripts/bench_rvc_qwen.py
# → ~/Library/Caches/vega-voice-lab/bench/rvc_qwen_bench_103.json
```

Scenarios (identical `en_short_say.wav` source):

- **A** Qwen unloaded, RVC warm
- **B** Qwen resident
- **C** Qwen actively generating (tok/s + RVC latency)

## Safety notes

- Do not flip `enabled=true` on the dirty `main` working tree until Companion/GUI diffs are integrated or rebased carefully.
- Do not commit weights. Do not train or download alternate models for this experiment.

## Measured on homemac (0.0.103)

Identical source: `en_short_say.wav` (~230 KB).

| Scenario | RVC infer_s | Notes |
|----------|-------------|-------|
| A Qwen unloaded (warm RVC) | 0.153 | load_s≈0.655 |
| B Qwen resident | 0.219 | wired≈13837.1 MB |
| C Qwen generating | 0.177 | Qwen during RVC ≈69.39 tok/s; alone ≈93.21 tok/s |

Swap used stayed ~2179 MB (no new growth in this run). Full JSON: `voice_lab/docs/rvc_qwen_bench_103.json`.



## Prosody B (0.0.104)

When English RVC is enabled, source `say` uses **`say_rate_en = 160`** (approved Prosody B).
Spanish native TTS is unchanged. No artificial clause pauses.
