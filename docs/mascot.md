# VEGA animated mascot

Procedural cyan **ring + rectangular eyes** in the liquid-glass header. Visual reference: [`mascot-base-geometry-4-states.png`](mascot-base-geometry-4-states.png).

## Architecture

| Layer | Where | Role |
|-------|--------|------|
| State mapping | `mascot_state.py` (+ mirrored in `ui_assets/mascot.js`) | Priority / conflict rules (unit-tested) |
| Renderer + animation | `ui_assets/mascot.js` | Canvas draw, interpolation, ambient, transients |
| Adapter | `ui_assets/app.js` (`syncMascot`) | Pushes existing poll/outcome signals (read-only) |
| Prefs | `localStorage` key `vega.mascot.prefs.v1` | Animated / Ambient / Reduced Motion |
| Settings UI | Appearance tab | Toggles + developer preview |

Brand PNG mark (`vega-mark-white.png`) stays on the left. Mascot sits centered in the header grid.

**Companion Mode** (see [`companion-mode.md`](companion-mode.md)) keeps this same canvas instance while the native window morphs; presentation scale/slot is CSS-only and does not remount or reset gaze/blink/ring state.

## Presence (size + colour)

- Canvas **128 CSS px** (DPR capped at 2). Header slot ~130×130; `window_height` bumped slightly so the larger mascot does not crush chrome.
- Primary stroke is **vivid high-chroma cyan** (`rgb≈20,230,255`). Idle brightness ~0.82 so resting state does not read grey/sad.
- Soft glow when focused (skipped for reduced-motion / unfocused).

## Base geometries

- **Idle** — open ring with a gap; horizontal resting eyes (readable rectangles, not hairline slits); ambient life when focused.
- **Listening** — same ring; larger square/vertical eyes; brighter.
- **Thinking** — segmented rotating ring; horizontal eyes.
- **Speaking** — three-segment ring; tall vertical eyes; amplitude pulse (preview or future TTS).

Variants: **Executing** (faster segments + pulse), **Delegating** (cooler segments), **Success** / **Error** (transient colour flash), **Muted** (dim Idle).

Eyes are drawn in screen space so they stay upright while the ring rotates.

## Eye personality (organic gaze)

Ambient Idle motion is a **character** layer (saccade + fixation + persistent gaze), not a sinusoidal icon wiggle:

| Layer | Behaviour |
|-------|-----------|
| Gaze | Discrete targets, fast saccades (~60–150 ms), fixation holds; **no auto-return to centre** |
| Searching | Multi-target sequence with variable fixations (replaces pendulum `scan`) |
| Blink | Independent asymmetric close/hold/open; may fire during fixation; double-blink rare |
| Behaviors | Weighted scheduler: `idle_relaxed` ~40%, `observing` ~25%, `attention_shift` ~15%, `curious` ~10%, `searching` ~7% |
| Expression | Subtle independent eye height scales (hard-capped asymmetry) for curiosity |
| Ring breath | Slow Idle ring drift + soft scale breath; eyes/ring stay independent |

Soft interrupt: ambient yields from the **current pose** into Listening/Thinking/etc. (no snap to neutral). Tunables: `GAZE` / `BLINK` / `BEHAVIOR` / `EXPR` in `mascot.js`. Ambient off / Reduced Motion keep correct static-ish state geometry.

## Signal → state (priority high → low)

Error → Success → Speaking → Executing → Delegating → Thinking → Listening → Muted → Idle

Rules of note:

- Always Listening **wake-armed / idle “listening” phase alone** does **not** map to Listening geometry — only active capture / speech / wake / transcribe / extended capture.
- **Preview mode** (`execute` off) never maps to Executing while busy → Thinking.
- **Speaking** in production requires a playback signal (`speaking_playback`). Until TTS exists, Speaking is developer-preview only.
- Transients flash then restore the underlying operational state via the same mapper.

## Integrations

| Signal | Wired now | Deferred |
|--------|-----------|----------|
| Focus / visibility | yes | — |
| `busy` / execute seg | yes | — |
| Speech phase (Whisper mic) | yes | — |
| Always Listening phases / extended | yes | — |
| Orch / response panel phases | yes | — |
| Outcome success/error + `executed` | yes | — |
| Maestro `response_source` | yes | — |
| TTS amplitude / playback | hook only (`speaking_playback`) | real engine |
| Mic hardware mute | prefs `muted` reserved | OS mute API |

## Performance notes

- Single `requestAnimationFrame` loop; paused when mascot disabled or document hidden.
- ~30 FPS focused; ~15 FPS unfocused; ~8 FPS static unfocused Idle.
- Canvas 128×128 CSS px, DPR capped at 2; soft glow skipped when unfocused / reduced motion.
- No GIF/video/network animation deps.

## Developer preview

Settings → Appearance → force state dropdown + behavior buttons (Relaxed / Observe / Curious / Search / Blink / Double blink). Forces visual state or ambient gestures only — no mic, LLM, Maestro, or speech side effects. Full animation lab (speed multiplier, live knobs, seed UI) is deferred.

## Eye ratio (operator lock 2026-12-13)

Reference: [`mascot-eye-ratio-ref.png`](mascot-eye-ratio-ref.png).

- Idle eyes are large horizontal rectangles (`eyeW≈0.36`, `eyeH≈0.16` of ring radius).
- Clear gap between eyes ≈ one eye width → `eyeGap ≈ 2× eyeW` (centre-to-centre).
- Do not shrink back to hairline/close-set eyes.

## Idle ring motion

Idle keeps a **slow continuous ring drift** (~16s/rev) so the gap never freezes as a letter C, plus a gentle breath between ambient eye gestures. Reduced Motion / unfocused still slow the drift.

## Speaking / TTS (live)

Production **Speaking** geometry is driven by `speaking_playback` from `VegaApi.get_tts_playback()`:

- `SpeechQueue.speaking` / queued chunks, and/or listening-gate `turn_open` while `[tts] enabled`
- UI polls ~120 ms during replies / when playback is active
- Developer preview `force_state=speaking` remains separate (no real TTS)

Amplitude is still procedural (`speakAmp`) until a meter exists for `say`.
