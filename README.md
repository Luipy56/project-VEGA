# VEGA

Local macOS voice/text assistant: **command → Laya / Qwen → tools**, with a liquid-glass GUI (pywebview) and a cyan mascot companion.

Current version: see `version.py` or `./run.sh --version`.

Architecture diagram: [test.ldeluipy.es/#vega](https://test.ldeluipy.es/#vega).

<p align="center">
  <img src="docs/gui-3.0/validation/interaction-idle.png" alt="VEGA Interaction mode" width="520" />
</p>

<p align="center">
  <img src="docs/gui-3.0/validation/companion.png" alt="VEGA Companion mascot" width="220" />
  &nbsp;&nbsp;
  <img src="docs/gui-3.0/validation/settings.png" alt="VEGA Settings" width="280" />
</p>

<p align="center"><sub>Interaction · Companion · Settings (GUI 3.0)</sub></p>

## Quick start

```bash
./install.sh
./scripts/build-listener.sh
./run.sh
```

**Desktop / Spotlight:** `./scripts/rebuild-macos-app.sh` then open **VEGA** from `~/Applications` or the Desktop.

```bash
./run.sh --text "Abre Chrome" --dry-run
./run.sh --version
```

## What you get

| Piece | Notes |
| --- | --- |
| **Input** | Type, macOS Dictation, or optional MLX Whisper |
| **Always Listening** | Wake word **VEGA** (Apple Speech or Whisper+VAD) |
| **Queue** | FIFO turns; **S/N** cancels the active turn and advances |
| **Voice** | Qwen3-TTS (Reference B) when enabled |
| **UI** | Interaction window + Companion mascot; amber = cancel, red = error, cyan = busy, green = ready |

## Permissions

Dictation / Microphone / Speech Recognition (for **VegaListener**) and Automation when Execute is on. Details in [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md).

## Docs

| Doc | Topic |
| --- | --- |
| [Architecture diagram](https://test.ldeluipy.es/#vega) | Live system map (Archify) |
| [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) | Install, speech, Always Listening, troubleshooting, agents |
| [`docs/gui-3.0/README.md`](docs/gui-3.0/README.md) | GUI 3.0 tokens and mockups |
| [`docs/VERSIONING.md`](docs/VERSIONING.md) | Version bumps |
| [`CHANGELOG.md`](CHANGELOG.md) | Release notes |
| [`AGENTS.md`](AGENTS.md) | Agent factory |

## Voice TTS weights (not in git)

VEGA can speak with experimental local TTS. **Model weights are not in this repository.**

| Piece | In git? | Where it lives |
| --- | --- | --- |
| DOOM VEGA RVC v2 (`Vega.pth` + `.index`, ~134 MB) | **No** | `~/Library/Caches/vega-voice-lab/models/` on homemac |
| Qwen3-TTS MLX runtime / weights | **No** | `~/Library/Caches/vega-voice-lab/qwen3-tts/` |
| RVC MLX toolchain + venv | **No** | `~/Library/Caches/vega-voice-lab/rvc-mlx-realtime/` |
| Adapter code (`context/tts_rvc.py`, `context/tts_qwen3.py`) | Yes | this repo |
| Docs / provenance | Yes | `voice_lab/docs/PROVENANCE.md`, `docs/tts_rvc_103.md`, `docs/tts_qwen3_105.md` |
| Approved ref clip `excerpt_01b_v1` | Yes | `assets/tts-refs/` |

Upstream RVC model: [InductiveGrub/Vega](https://huggingface.co/InductiveGrub/Vega) (community weights; no clear license on the card). Do **not** commit `*.pth` / `*.index` or the Voice Lab cache. See `.gitignore` and `config.toml` (`[tts_rvc]` / `[tts_qwen3]` — off by default; “Weights not in git”).

Product trail: Redmine **#8564**.

## License / notices

Third-party attributions: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
