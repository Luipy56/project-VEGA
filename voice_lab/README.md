# VEGA Voice Lab (experimental)

Offline proof-of-concept: `macOS say` → WAV → DOOM VEGA RVC v2 (MLX) → WAV.

**Not** the default TTS path. Production remains macOS `say`.

## Quick start (homemac)

1. **Weights are not in git.** DOOM VEGA RVC (`Vega.pth` + index, ~134 MB) and the isolated MLX toolchain live only under `~/Library/Caches/vega-voice-lab/` on homemac. Do not commit `*.pth` / `*.index`.
2. Provenance and redistribution rules: `docs/PROVENANCE.md`. Bench notes: `docs/REPORT.json`.
3. Product trail: Redmine issue **#8564**.
4. Convert samples with the cache runner or `uv run rvc-mlx convert` inside the cached `rvc-mlx-realtime` checkout.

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
