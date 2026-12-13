## Run the app

**Desktop / Spotlight:** after `./scripts/rebuild-macos-app.sh` (or `./scripts/install-desktop-app.sh`), open **VEGA** from the Desktop or Cmd+Space. The `.app` lives in `~/Applications/VEGA.app` and `~/Desktop/VEGA.app` and launches `./run.sh`.


# project-VEGA (PoC)

Local macOS command Pre-PoC: **text (typed, macOS Dictation, or optional MLX Whisper) → Ollaya (`laya:multilingual`) → fixed Python tools**.

## Speech input

| Mode | Default | Behavior |
| --- | --- | --- |
| **macOS Dictation** | Yes | Focus the command field, press the Dictation key/shortcut, speak, then Enter/Run. VEGA does not capture mic audio or load Whisper. |
| **MLX Whisper** | Optional | Gear → Settings → MLX Whisper. Press the mic to record, press again to stop. Transcription is inserted for review — never auto-executed. |

Whisper runs in a **short-lived isolated subprocess**. Selecting the mode does nothing until you record; after transcription the worker exits and releases model memory.

## UI

Compact native macOS utility window built with **pywebview** (WKWebView) and system **vibrancy** for a liquid-glass look. Python still owns Ollaya, intents, guards, and tools.

Visual direction is inspired by [raro42/mac-stats](https://github.com/raro42/mac-stats) (MIT) — see `THIRD_PARTY_NOTICES.md`.

## Install / run

```bash
cd project-VEGA
./install.sh
./scripts/build-listener.sh
./scripts/smoke_ui_launch.sh
./run.sh
```

### Optional Whisper setup

```bash
./install-whisper.sh
```

This installs `mlx-whisper` + `sounddevice` and downloads model weights (`mlx-community/whisper-large-v3-turbo` by default). Mode switches never download models.

```bash
./run.sh --text "Abre Chrome" --dry-run
./run.sh --evaluate tests/eval_intents.jsonl
.venv/bin/python -m unittest tests.test_core tests.test_speech_isolation -v
```

## Workflow

1. Focus the **command** field (focused on launch).
2. **Dictation (default):** type, or press the **macOS Dictation** key and speak.
3. **Whisper (optional):** open the gear Settings popover, choose MLX Whisper, use the mic button to record/stop.
4. Press **Enter** or **Run** after the text is in the field.
5. With **Execute** off (default), VEGA only previews the intent.
6. Enable **Execute** to run supported tools.
7. **Details** (collapsed by default) shows Ollaya / timing / worker diagnostics.

Enter waits briefly so Dictation can finish inserting text before submit. First Whisper transcription after install incurs model-load latency in the worker (by design).

## Permissions

| Need | Why |
| --- | --- |
| **Dictation** (System Settings → Keyboard → Dictation) | System inserts text into the WebKit field |
| **Microphone** for Dictation | Granted to macOS Dictation, not to VEGA’s Python process |
| **Microphone** for Whisper | Granted to the Terminal/IDE that launches Python when Record is used |
| **Automation** | Chrome / Terminal / Finder / volume when Execute is on |

## Configuration

`config.toml` `[speech]`:

- `input_mode` — `macos_dictation` (default) or `mlx_whisper`
- `whisper_model` — HF repo / local path (must be cached unless installed via `install-whisper.sh`)
- `language` — `auto` | `en` | `es`
- `max_seconds`, `timeout_seconds`

## Frozen classifier settings

Catalogue, threshold (`0.55`), and lexical guards are frozen. `chrome_new_window` and `terminal_new_window` remain **preview-only**.



## Always Listening (Phase 1.1)

Always Listening uses the isolated `VegaListener.app` helper (not in-process audio). Grant **Microphone** and **Speech Recognition** to **VegaListener** in System Settings. Closing the VEGA window always quits cleanly.


Hands-free wake word **VEGA** using Apple on-device `SFSpeechRecognizer` (macOS 15.x).

* Default **off**. Independent from **Execute**.
* Permissions (same Python process): **Microphone** + **Speech Recognition** for Terminal/Python.
* Live transcript appears above the command field while listening (focus-safe); short commands still require wake word **VEGA**.
* **Extended Voice Request Mode** (long prompts): say **“VEGA, escucha esto”** / **“Escucha, VEGA”** / **“Escúchame, VEGA”** to capture many ASR finals without mid-pause submit; finish with **“VEGA, he terminado”** (or Send) / discard with **“VEGA, cancela”** (or Cancel). Control phrases are deterministic (not Laya/Qwen). Config: `[extended_voice]` in `config.toml`.
* Menu bar **VEGA** stays available when the window is closed.
* Closing the window hides it; **Quit VEGA** from the menu stops the mic.
* Swabble (MIT) inspired wake/cooldown patterns, but Swabble itself needs macOS 26 SpeechAnalyzer APIs and is not embedded.

```bash
# build listener binary (once / after Xcode updates)
./scripts/build-listener.sh
./run.sh
```

Then: Settings → Always Listening, or menu bar → Always Listening: On. Say **“VEGA, open Chrome”**.

## Versioning

Source: `version.py` (now **v0.0.1**).

* Patch bumps on every material update: `./scripts/bump_version.py`
* Minor / major only when the operator asks: `--minor` / `--major`
* Details: `docs/VERSIONING.md`

```bash
./run.sh --version
```

## Notes

- Console line `error messaging the mach port for IMKCFRunLoopWakeUpReliable` is benign macOS Input Method Kit noise during Dictation/IME. `./run.sh` filters it; set `VEGA_SHOW_OS_LOGS=1` to show OS logs.
- Model score = `probabilities[selected]`; API `confidence` only in Details.
- Rejection eval files under `tests/` are development/regression, not an independent final hold-out.
- Optional `always_on_top` lives in `config.toml` `[ui]` (default off).


## Troubleshooting

### Log size / rotation

Persistent JSONL logs live under `logs/` (`vega.log`, `vega-listener.log`).

- Per-file rotate at **2 MiB** (keep 3 backups: `.1` `.2` `.3`)
- Directory budget **20 MiB** (oldest rotations pruned first)
- Env overrides: `VEGA_LOG_DIR`, `VEGA_LOG_MAX_BYTES`, `VEGA_LOG_KEEP`, `VEGA_LOG_DIR_MAX_BYTES`

### Always Listening stops or flickers

1. Open `logs/vega.log` and `logs/vega-listener.log` (menu **Open Logs**).
2. Look for `listener.recovery_*` and Apple `domain`/`code` fields.
3. Error **301** during a restart is normal if `intentional` is true. If Always turns off by itself on a current build, file a bug with the log excerpt.
4. Permissions: grant Microphone + Speech Recognition to **VegaListener**.

### Menu bar missing

VEGA installs the status item only on the Cocoa main thread after the window loads. If logs show `menu.install_schedule_failed`, relaunch once. Nested ObjC class errors are fixed in v0.0.10+.

### WKWebView transparent background warning

`-[WKWebView _setDrawsTransparentBackground:] is deprecated` comes from **pywebview**, not VEGA application code. Harmless for Liquid Glass; do not “fix” by breaking vibrancy.


## Always Listening engines

VEGA supports two local Always Listening engines (one mic owner at a time):

1. **Apple Speech** (default) — existing `VegaListener.app` / SFSpeechRecognizer.
2. **MLX Whisper + VAD** — energy VAD segments speech, then MLX Whisper transcribes in an isolated long-lived worker. Model loads only while this engine is enabled.

Select the engine in **Settings → Recognition engine**. Manual Dictation / one-shot Whisper remain separate under Manual Speech Input.

Upstream references reviewed while designing Whisper+VAD: mlx-examples/whisper, mlx-audio streaming notes, whisper.cpp `stream` example, Silero VAD (not vendored; energy VAD used to avoid a PyTorch stack). See `docs/dual_engine_validation.md`.

## Roadmap (planned vs implemented)

| Phase | Status | Summary |
| --- | --- | --- |
| 1.x Pre-PoC | **Implemented** | Dictation / Whisper / Always Listening → Laya → fixed tools; Liquid Glass UI; autoagents |
| **2A** Temporal Context Engine | **Planned only** | Rolling in-RAM transcript buffer; wake still required to act |
| **2B** Context-Aware LLM | **Planned only** | Local generative LLM for short context answers |
| **2C** Maestro Integration | **Planned only** | Delegate structured tasks to Maestro |

Details: [`docs/phase2_temporal_context.md`](docs/phase2_temporal_context.md), Sentinel plan [`docs/phase2_sentinel_plan.md`](docs/phase2_sentinel_plan.md), FEATs in `agents/tasks/hold/phase2/`, review [`docs/phase2_sentinel_review.md`](docs/phase2_sentinel_review.md). Do not treat Phase 2 as shipped.

## Agent factory (autoagents)

See `AGENTS.md` and `docs/agent-loop.md`. Run `./agents/agent-loop.sh help`.

## Agent Local harness (0.0.75+)

Qwen conversational decisions default to **Pydantic AI** against the Mac's local Ollama (`qwen3.5:9b`). See `docs/pydantic_ai_backend.md`. Rollback: `[agent] backend = "agent_local"` or `"ollama_structured"`, or `VEGA_AGENT_BACKEND=agent_local`.

### Agent Local harness tests

```bash
python scripts/test_agent_local_harness.py
python scripts/test_agent_local_harness.py --category session-memory,session-resume
```

See `docs/agent_local_harness_report.md`.

### Agent backends

- `pydantic_ai` (default) — native tools + conversation memory
- `agent_local` — Cursor Agent Local + Ollama; prompt variants a0/a1
- `ollama_structured` — legacy structured loop

See `docs/agent_backends_comparison.md` and `docs/pydantic_ai_backend.md`.

