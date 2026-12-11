# Dual Always Listening engines — validation notes

Date: 2026-12-11  
Host: macOS 15.7.9, Apple Silicon, model `mlx-community/whisper-large-v3-turbo` cached offline.

## Upstream review (brief)

| Project | Reuse decision |
|---------|----------------|
| mlx-examples/whisper / existing `speech/whisper_worker.py` | Reuse MLX transcribe API; Always Listening uses a **long-lived** worker so the model stays loaded only while Whisper engine is on |
| mlx-audio web-ui streaming | Pattern reference for VAD→segment→transcribe; **no** WebSocket server added |
| whisper.cpp `examples/stream` | Sliding-window / VAD ideas only; not adopted as runtime |
| Silero VAD | Attractive ONNX option; deferred — energy VAD keeps deps at sounddevice+numpy for macOS 15 PoC |

## Engines

- `apple` — production Swift helper (unchanged binary protocol).
- `whisper` — `speech/whisper_always_worker.py` + `listen/vad.py`.

Switching stops both processes before starting the selected one.

## Automated

```bash
.venv/bin/python -m unittest tests.test_wake tests.test_engine_switch tests.test_recovery tests.test_log_rotation tests.test_ui_launch_order -q
./scripts/smoke_ui_launch.sh
```

## Manual (operator)

1. Apple Speech Always Listening: `VEGA, abre Chrome` / `Abre Chrome, VEGA`.
2. Settings → MLX Whisper + VAD → enable Always; wait for Listening (model load may take several seconds once).
3. Same commands; confirm only one `vega-listener` **or** whisper worker owns the mic (`ps`).
4. Switch engines while enabled; confirm previous worker exits.
5. Disable Always → whisper worker gone; Apple helper gone.
6. Offline: with Wi‑Fi off, Whisper still works if weights are cached.

## Measurements

Fill after live soak on device — do not fabricate. Log paths: `logs/vega.log`, `logs/vega-whisper.log`.
