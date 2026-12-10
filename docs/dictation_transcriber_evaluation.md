# DictationTranscriber evaluation (Project VEGA)

Date: 2026-12-11  
Host under test: Yoel MacBook Pro — **macOS 15.7.9** (24G830), Swift 6.1.2  
Production Always Listening: `SFSpeechRecognizer` via `VegaListener.app` (unchanged)

## 1. Research summary

Apple’s WWDC25 Speech stack introduces:

| API | Role | Availability |
|-----|------|--------------|
| `SpeechAnalyzer` | Session that routes audio through speech modules | **macOS 26.0+** |
| `DictationTranscriber` | STT module “similar to system dictation”, compatible with older devices *within the new API* | **macOS 26.0+** |
| `SpeechTranscriber` | **New** long-form / live STT model (Notes, etc.) | **macOS 26.0+** (+ hardware constraints) |
| `AssetInventory` | Install/reserve on-device model assets | **macOS 26.0+** |

Sources: Apple docs for each type; WWDC25 session 277.

### Critical model fact

Apple documents that `DictationTranscriber` uses the **same** speech-to-text ML models as:

- system Dictation features, **or**
- `SFSpeechRecognizer` when configured for **on-device** operation,

and that it **does not** support locales that `SFSpeechRecognizer` only supports via the network.

Therefore:

- Adopting `DictationTranscriber` alone is **unlikely** to magically match the “great” interactive Dictation UX quality if that UX is benefiting from a different code path, session shape, or (when allowed) network enhancement.
- The API that Apple positions as the **new, better** on-device engine is `SpeechTranscriber`, not `DictationTranscriber`.
- Both still require **macOS 26+** on this project’s timeline.

## 2. Compatibility verification (this host)

Performed on-device (no speculation):

```text
sw_vers → macOS 15.7.9 / 24G830
swiftc probe with `DictationTranscriber.self`
  → error: cannot find 'DictationTranscriber' in scope
SFSpeechRecognizer → compiles and is what production uses
```

No Xcode 26 app bundle present under `/Applications` for an alternate SDK on this machine.

**Installed locales / AssetInventory:** cannot be queried — types do not exist on the 15.x SDK.

**Automatic asset download:** not attempted (and not possible).

## 3. PoC implementation status

Scaffold lives at:

`experiments/apple-dictation-transcriber/`

| Deliverable | Status |
|-------------|--------|
| Standalone Swift package layout | Done (gated) |
| `run.sh` compatibility probe | Done |
| Live mic + SpeechAnalyzer session | **Blocked** (needs macOS 26) |
| Offline inference test | **Blocked** |
| EN/ES accuracy comparison vs VegaListener | **Blocked** |
| CPU/memory/latency soak | **Blocked** |

Wake-word helper for the experiment (`WakeGate.swift`) implements the brief’s **anywhere-in-utterance** rule. Production VEGA remains start-anchored and was not modified.

## 4. Comparison vs current listener (as far as evidence allows)

| Metric | Current `SFSpeechRecognizer` listener | DictationTranscriber PoC |
|--------|----------------------------------------|---------------------------|
| Runs on macOS 15.7.9 | Yes | **No** |
| On-device capable | Yes (`requiresOnDeviceRecognition`) | Designed on-device (macOS 26) |
| Continuous Always Listening | Yes (with restart/301 recovery) | Unknown until 26+ soak |
| Same models as on-device SFSpeech? | N/A (it *is* SFSpeech) | Apple: **yes** for DictationTranscriber |
| New long-form model | No | Via **SpeechTranscriber**, not DictationTranscriber |
| Offline verified here | Production path only | Not runnable |

No fabricated accuracy or latency numbers.

## 5. Integration feasibility (theoretical)

If/when macOS 26 is available:

- JSON-lines IPC used by `AppleListenerProcess` can likely stay stable (swap helper binary).
- Recovery controller in Python can stay; confirm whether SpeechAnalyzer still needs session rotation.
- Background / unfocused listening must be re-validated (TCC + audio session).
- Do **not** replace production until offline soak + EN/ES command set beat or match current helper.

## 6. Recommendation

**Do not adopt DictationTranscriber on the current fleet Mac (15.7.9).**  
**Do not replace the production listener based on this research alone.**

Next gated steps (operator decision):

1. Upgrade a test Mac to **macOS 26**, or obtain access to one.
2. Re-run `experiments/apple-dictation-transcriber/run.sh`.
3. Prefer evaluating **`SpeechTranscriber`** (new model) *and* `DictationTranscriber` side by side — DictationTranscriber alone may be a lifecycle API upgrade over SFSpeech without a quality jump.
4. Only after offline + soak evidence, consider swapping `VegaListener`.

Parked related idea (unchanged): wake-with-Speech → hand off to system Dictation shortcut remains a separate UX experiment (`docs/stability_audit.md`).

## 7. How to reproduce the blocker

```bash
cd ~/Repos/project-VEGA/experiments/apple-dictation-transcriber
./run.sh
# expected on macOS 15: non-zero exit, clear "requires macOS 26" message
```
