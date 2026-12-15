# VEGA

Local macOS voice/text assistant: **command → Laya / Qwen → tools**, with a liquid-glass GUI (pywebview) and a cyan mascot companion.

Current version: see `version.py` or `./run.sh --version`.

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
| [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) | Install, speech, Always Listening, troubleshooting, agents |
| [`docs/gui-3.0/README.md`](docs/gui-3.0/README.md) | GUI 3.0 tokens and mockups |
| [`docs/VERSIONING.md`](docs/VERSIONING.md) | Version bumps |
| [`CHANGELOG.md`](CHANGELOG.md) | Release notes |
| [`AGENTS.md`](AGENTS.md) | Agent factory |

## License / notices

Third-party attributions: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
