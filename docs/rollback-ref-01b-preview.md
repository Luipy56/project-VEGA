# Rollback: 0.0.107 Preview Reference B → excerpt_01

## What changed
Preview uses `excerpt_01b_v1` (trimmed @ 13.100s) to avoid Qwen3-TTS ICL tail leak (`cells`/`else`).

## Rollback Preview only (leave stable 0.0.106 alone)

1. Edit worktree `~/Repos/project-VEGA-wt-107-ux/context/tts_qwen3.py`:
   - set `DEFAULT_REF_*` back to `refs/excerpt_01.wav` / `.txt`
2. In `config.toml` `[tts_qwen3]` and `config.local.toml`, point `ref_audio` / `ref_text_path` back to `excerpt_01`.
3. Rebuild: `bash scripts/rebuild-macos-preview-107.sh`
4. Do **not** delete `excerpt_01b_v1` assets (keep for re-promote).

Original files (must remain):
- `~/Library/Caches/vega-voice-lab/refs/excerpt_01.wav`
- `~/Library/Caches/vega-voice-lab/refs/excerpt_01.txt`

Stable app ProjectRoot must stay `project-VEGA-release-0.0.106`.
