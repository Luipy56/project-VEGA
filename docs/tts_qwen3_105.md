# VEGA 0.0.105 — Native Qwen3-TTS (experimental)

Opt-in English backend: **Qwen3-TTS 1.7B Base 8-bit (MLX)** with approved DOOM VEGA ref `excerpt_01`.

## Defaults

- Disabled (`[tts_qwen3] enabled = false`).
- Spanish: native macOS `say`.
- Priority when enabled: **Qwen3 > RVC > say**.
- Do not enable `[tts_qwen3]` and warm `[tts_rvc]` together; RVC loads only on fallback.

## Activate (opt-in)

From the isolated worktree `~/Repos/project-VEGA-wt-qwen3tts-aqua` (branch `wt/qwen3tts-aqua-105`):

```bash
cd ~/Repos/project-VEGA-wt-qwen3tts-aqua
# Needs the project .venv (Python ≥3.11). Bare /usr/bin/python3 is 3.9 and fails on tomllib.
./scripts/launch_qwen3_aqua.sh
# equivalent:
#   export VEGA_TTS=1 VEGA_TTS_QWEN3=1 VEGA_TTS_RVC=0
#   ./run.sh
```

Or set in a **local** config override (do not commit enabled=true to shared defaults):

```toml
[tts_qwen3]
enabled = true
idle_unload_s = 120
```

## Rollback

```bash
unset VEGA_TTS_QWEN3
# or:
export VEGA_TTS_QWEN3=0
# restore prior EN path:
export VEGA_TTS_RVC=1   # Voice A + Prosody B
```

Installed `VEGA.app` and dirty `main` are untouched.

## Constraints

- Ref: `~/Library/Caches/vega-voice-lab/refs/excerpt_01.{wav,txt}` only.
- No Prosody C segmentation.
- Idle unload reclaims MLX (~8 GB peak observed in Phase 0).
- Failure before audible play → one RVC (or say) fallback; never double-speak.

## Automated accept

```bash
cd ~/Repos/project-VEGA-wt-qwen3tts-aqua
VEGA_TTS_QWEN3=1 python3 scripts/accept_aqua_qwen3_105.py
# synth-only (faster CI-style): VEGA_QWEN3_ACCEPT_NO_PLAY=1
```

Human listening in real Aqua is still required before any production enable.
