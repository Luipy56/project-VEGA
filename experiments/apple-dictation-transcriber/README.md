# Experiment: Apple SpeechAnalyzer + DictationTranscriber

Isolated PoC for Project VEGA. **Does not** touch the production `VegaListener` / Always Listening path.

## Status on this machine (2026-12-11)

| Check | Result |
|-------|--------|
| Host macOS | **15.7.9** (24G830) |
| Swift | 6.1.2 (targeting macosx15.0) |
| `import Speech` | OK |
| `SFSpeechRecognizer` | OK (production engine) |
| `DictationTranscriber` | **Unavailable** — compile error: type not in scope |
| `SpeechAnalyzer` | Requires **macOS 26.0+** (WWDC25 / Apple docs) |

**Conclusion:** a runnable DictationTranscriber PoC cannot execute on Yoel’s MacBook until the OS is upgraded to macOS 26 (or a machine that already runs it). Asset download / offline inference tests are blocked for the same reason.

See also: `docs/dictation_transcriber_evaluation.md`.

## Intent (when macOS 26+ is available)

1. Capture mic audio locally.
2. Run `SpeechAnalyzer` + `DictationTranscriber` **on-device only** (no cloud fallback).
3. Stream partial/final text; detect endpoints.
4. Wake word `VEGA` (case-insensitive, whole word, **anywhere** in the completed utterance for this experiment only — production VEGA still uses start-anchored matching).
5. Print extracted commands; do not call Ollaya or tools.
6. Structured logs under `results/`.

## Build / run (macOS 26+ only)

```bash
cd experiments/apple-dictation-transcriber
./run.sh --locale es_ES
# Offline check after assets are installed (do not download without operator OK):
./run.sh --locale es_ES --offline-check
```

On macOS 15, `./run.sh` runs the **compatibility probe** and exits non-zero with a clear message.

## Layout

```text
experiments/apple-dictation-transcriber/
├── README.md                 (this file)
├── Package.swift             (SwiftPM stub for macOS 26+)
├── Sources/DictationPoC/
│   ├── main.swift            (entry + compatibility gate)
│   ├── Compatibility.swift   (API / OS checks)
│   ├── WakeGate.swift        (experiment wake rules)
│   └── AnalyzerSession.swift (#available macOS 26 stubs)
├── run.sh
├── scripts/probe_api.sh
└── results/                  (gitignored runtime logs)
```

## Restrictions (from brief)

- No production listener changes.
- No Dictation keyboard-shortcut simulation.
- No automatic language-model downloads without operator authorization.
- No fabricated offline measurements.
