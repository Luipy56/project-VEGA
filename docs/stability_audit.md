# VEGA Always Listening — Stability Audit

## 1. Architecture and lifecycle

Always Listening uses an isolated Swift helper (`VegaListener.app`) talking JSON-lines over stdout.

```text
UI (pywebview) → AlwaysListenManager → AppleListenerProcess → vega-listener
                     ↑ poll get_always_listen()          ↓ JSON IPC (stdout)
                     logs/vega.log                       logs/vega-listener.log
```

Lifecycle states (manager `phase`): `disabled → starting → listening → speech/wake/processing → recovering → error`.

Recognition sessions inside the helper have a monotonic `session_id`. Stale callbacks from an old session are ignored.

## 2. Findings (severity)

| Sev | Finding | Status |
|-----|---------|--------|
| P0 | Python treated every IPC `error` (including Apple 301 cancel) as fatal and set `enabled=False` | **Fixed** |
| P0 | Intentional cancel during silence/final restart emitted as fatal `error` | **Fixed** |
| P1 | stderr debug lines re-injected into `on_event` → duplicate `vega-listener:` prefixes | **Fixed** |
| P1 | Nested PyObjC `NSObject` subclasses on each menu install → "overriding existing Objective-C class" | **Fixed** |
| P2 | Menu install scheduled from `loaded`+`shown` without stable installer class | **Fixed** |
| P3 | WKWebView `_setDrawsTransparentBackground:` deprecation comes from **pywebview**, not VEGA code | Documented only |

## 3. Reproduction

1. Enable Always Listening, leave silence for >1s after speaking, or speak a short phrase.
2. Observe helper restart (`silence` / `final`) and historically a 301 cancel.
3. On v0.0.9 and earlier, manager disabled listening; UI switch flipped off.

## 4. Evidence

- `listen/manager.py` previously: `if et == "error": self.enabled = False`.
- Swift `scheduleRestart` cancels the active `SFSpeechRecognitionTask`, which surfaces as `kLSRErrorDomain` / **301**.
- Apple documents 301 as “request was canceled”; 1110 as no-speech — both expected in continuous listen.

## 5. Root causes vs hypotheses

- **Confirmed:** 301 during VEGA-initiated restart was misclassified as fatal.
- **Confirmed:** preference OFF was applied by manager, not by the user.
- **Confirmed:** duplicate console lines came from Swift stderr + Python print + `on_event` debug echo.
- **Confirmed:** menu class override from nested `class Target(NSObject)` / `_MainInstaller`.
- **Hypothesis (open):** under heavy load, Apple may still cancel unexpectedly; recovery backoff covers this.

## 6. Fixes applied

- Recoverable errors keep Always Listening **enabled**; phase=`recovering` with bounded exponential backoff.
- Swift marks intentional cancels; unexpected 301 still recovers without killing preference.
- Session IDs ignore stale callbacks.
- Structured JSONL logs under `logs/`.
- Stable module-level PyObjC menu classes; Open Logs menu item.

## 7. Validation

See `docs/validation.md`.

## 8. Remaining risks

- Apple Speech service outages (1101/1107) may exhaust recovery after 8 attempts — user must toggle Always again.
- Enhanced (non on-device) mode quality depends on Apple network speech availability.
- Menu bar still requires Cocoa main thread; if pywebview changes threading, re-validate.

## Parked option (not implemented)

**Wake → Dictation handoff:** use continuous Apple Speech only to detect the wake word `VEGA`, then release the mic and trigger macOS Dictation for the command (same quality path as the system Dictation control). Resume Always Listening afterward.

Why parked: needs mic handoff, accessibility/shortcut simulation, focus management, and a two-phase UX (`VEGA` then command). Revisit when Always Listening quality is the main gap.



## Dual engines (2026-12-11)

Added selectable **MLX Whisper + VAD** Always Listening engine beside Apple Speech. Shared recovery/logging/wake gate; exclusive mic ownership on switch. Energy VAD chosen over Silero for dependency weight on macOS 15.
