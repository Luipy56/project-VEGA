# Reuse notes (bounded ~30 min review)

Environment reviewed: Apple Silicon (arm64), macOS 15.7.9, 36 GB RAM, Homebrew Python 3.12.16, Ollaya 0.18.0 (MLX engine).

## Ollaya (required)

- Inspected: https://ollaya.dev/docs/quickstart, https://ollaya.dev/docs/api, live install `0.18.0`.
- Useful: `POST /api/decide` with `model` / `state` / `questions`; choice answers expose `choice`, `confidence`, and `probabilities`; durations in nanoseconds; **no implicit pulls** on decide.
- Reused: native HTTP client against `/api/decide` and `/api/tags`; model score = `probabilities[selected]`; `confidence` only in Details.
- Omitted: TypeSafe SDK, Modelfile packaging for v1, `extras: ["laya"]` until core works.
- Verified local request for `laya:multilingual` on `Abre Chrome` → `chrome_open` @ 1.0.

## MLX Whisper

- Inspected: https://github.com/ml-explore/mlx-examples/blob/main/whisper/README.md (package `mlx-whisper`); recovered Phase 1A patterns from `speech.cpython-312.pyc` (MicRecorder / auth / resample / silence diagnosis).
- Useful: `mlx_whisper.transcribe(audio, path_or_hf_repo=…)`; numpy float / WAV; multilingual `mlx-community/whisper-large-v3-turbo`.
- Reused: capture diagnostics + resample; **isolated** via `speech.whisper_worker` subprocess (HF offline unless `install-whisper.sh`).
- Omitted: in-process model warm on UI startup; persistent STT service; whisper.cpp.

## Jev Voice

- Inspected: README + `jev_voice/actions.py` via raw GitHub (no full clone).
- Useful patterns: `osascript` via argv (not shell), volume get/set/mute, bounded timeouts, separation of capture / STT / decide / actions.
- Reused: architectural separation and AppleScript volume/window style — **not** copied source.
- Omitted: hosted Jev, wake word, Caps Lock remap, Accessibility, planner/Ollama, overlay.

## Kev Voice (skim)

- Inspected: README pointers only (`Sources/Views.swift`, `AppModel.swift`, cancellation/validation notes).
- Useful: compact async state + cancel-before-act mindset.
- Omitted: Swift port, Accessibility discovery, multi-step loop.

## Jev CUA (skim)

- Inspected: architecture doc headline patterns (request / action / cancel / observed result).
- Useful: distinguish request-sent vs verified outcomes.
- Omitted: cloud calls, dynamic catalogue, observe/act loop.

## mac-stats UI (Phase 1B redesign)

- Inspected: https://github.com/raro42/mac-stats — screenshot `docs/screens/apple.png`, theme CSS (`themes/apple`), Tauri window notes.
- Useful: frosted panel tokens, inset edge-light borders, SF Pro hierarchy, compact utility density; macOS vibrancy / translucent shell concept.
- Reused: visual patterns only (reimplemented in `ui_assets/`). Attribution in `THIRD_PARTY_NOTICES.md` (MIT).
- Omitted: Rust/Tauri stack, metrics gauges, Electron-like packaging.

## pywebview

- Inspected: pywebview Cocoa backend (`transparent` + `vibrancy` → `NSVisualEffectView`), JS API bridge.
- Reused: native WKWebView window hosting local HTML/CSS/JS; `js_api` for CommandService; Dictation-compatible `<textarea>`.
- Omitted: Flask/WSGI server, Qt/GTK backends, Electron.

## Licenses

- No third-party source files were copied into this tree. Patterns are reimplemented. Upstream projects remain MIT / their own licenses for future reference if code is later vendored. See `THIRD_PARTY_NOTICES.md` for mac-stats.
