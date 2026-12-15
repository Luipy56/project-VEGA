# VEGA Voice Lab (experimental)

Offline proof-of-concept: `macOS say` → WAV → DOOM VEGA RVC v2 (MLX) → WAV.

**Not** the default TTS path. Production remains macOS `say`.

## Quick start (homemac)

1. Weights + isolated toolchain live under `~/Library/Caches/vega-voice-lab/` (not in git).
2. See `docs/PROVENANCE.md` and `docs/REPORT.json`.
3. Convert samples with the cache runner or `uv run rvc-mlx convert` inside the cached `rvc-mlx-realtime` checkout.

## Config stub

```toml
[tts_rvc]
enabled = false
```

When disabled, VEGA must not import MLX/RVC.

## Recommendation

See `docs/REPORT.json`: keep as Voice Lab; do not default-enable until human speaker listen and Qwen-resident latency are accepted.


## Production adapter (0.0.103)

See `docs/tts_rvc_103.md` on branch `wt/rvc-0.0.103`. Opt-in `[tts_rvc]`; English RVC only.
