# VEGA

Local macOS voice/text assistant: **command → Laya / Qwen → tools**, with a light Liquid Glass GUI (pywebview) and a cyan mascot companion.

Current version: see `version.py` or `./run.sh --version`. This tree is **0.0.138**. The design target **0.1.0** is not released.

Architecture diagram: [test.ldeluipy.es/#vega](https://test.ldeluipy.es/#vega).

<p align="center">
  <img src="docs/0.0.138/02-main.png" alt="VEGA Interaction mode" width="320" />
</p>

<p align="center">
  <img src="docs/0.0.138/08-companion.png" alt="VEGA Companion mascot" width="180" />
  &nbsp;&nbsp;
  <img src="docs/0.0.138/05-settings-models.png" alt="VEGA Settings Models" width="240" />
  &nbsp;&nbsp;
  <img src="docs/0.0.138/01-initialization.png" alt="VEGA Initialization" width="240" />
</p>

<p align="center"><sub>Interaction · Companion · Settings · Initialization (0.0.138)</sub></p>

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


## Brain and launcher

VEGA Core is the default brain. Start the app with `./run.sh`.
Diagnostics stay off unless `VEGA_CORE_DIAG=1`.
Live Maestro stays disabled until a later acceptance.
Legacy harnesses run only when `[agent] backend` or `VEGA_AGENT_BACKEND` selects them.
Core does not fall back to those harnesses.

## What you get

| Piece | Notes |
| --- | --- |
| **Input** | Type, macOS Dictation, or optional MLX Whisper |
| **Always Listening** | Wake word **VEGA** (Apple Speech or Whisper+VAD) |
| **Queue** | FIFO turns; **S/N** cancels the active turn and advances |
| **Voice** | Qwen3-TTS (Reference B) when enabled |
| **UI** | Light Liquid Glass: Interaction, Settings, Companion, Initialization |
| **Models** | Settings lists installed Ollama models. Apply loads and verifies before persist |

## Permissions

Dictation / Microphone / Speech Recognition (for **VegaListener**) and Automation when Execute is on. Details in [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md).

## Docs

| Doc | Topic |
| --- | --- |
| [Architecture diagram](https://test.ldeluipy.es/#vega) | Live system map (Archify) |
| [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) | Install, speech, Always Listening, troubleshooting, agents |
| [`docs/gui-3.0/README.md`](docs/gui-3.0/README.md) | Earlier GUI 3.0 tokens and mockups |
| [`docs/VERSIONING.md`](docs/VERSIONING.md) | Version bumps |
| [`CHANGELOG.md`](CHANGELOG.md) | Release notes |
| [`AGENTS.md`](AGENTS.md) | Agent factory |

## VEGA Doom voice (Qwen3-TTS)

The Doom VEGA speaking voice is **reference-conditioned Qwen3-TTS** (zero-shot / ICL), not a fine-tune checked into git, and not the experimental RVC path.

**Same voice on another Mac** = this repo + the public Qwen3-TTS Base model from Hugging Face + a short local setup.

| Piece | In this repo? | What it is |
| --- | --- | --- |
| Reference B clip (`excerpt_01b_v1`) | **Yes** — `assets/tts-refs/` | Our voice identity (~616 KB wav + transcript) |
| Adapter / wiring | **Yes** — `context/tts_qwen3.py`, `[tts_qwen3]` in `config.toml` | How VEGA calls TTS |
| Qwen3-TTS Base (MLX) | **No** | Download from [`mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit`](https://huggingface.co/mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit) |
| Voice Lab Python env | **No** | Built under `~/Library/Caches/vega-voice-lab/qwen3-tts/` |

Minimum setup after clone (Apple Silicon):

1. Install / sync the Qwen3-TTS Voice Lab env (see [`docs/tts_qwen3_105.md`](docs/tts_qwen3_105.md)).
2. Copy the repo ref into the runtime cache (or use a release/preview script that does this):

```bash
mkdir -p ~/Library/Caches/vega-voice-lab/refs
cp assets/tts-refs/excerpt_01b_v1.wav \
   assets/tts-refs/excerpt_01b_v1.txt \
   ~/Library/Caches/vega-voice-lab/refs/
```

3. Enable TTS locally (`[tts_qwen3] enabled = true`, or `VEGA_TTS=1 VEGA_TTS_QWEN3=1`). Defaults stay off.

Without the HF model there is no synthesis. Without Reference B, Qwen3 speaks but **not** as VEGA Doom. The community RVC weights are optional fallback only and are **not** required for this voice.

Product trail: Redmine **#8564**.

## License / notices

Third-party attributions: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
