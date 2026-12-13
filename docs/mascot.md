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

## Eye personality (Astro Bot energy)

Ambient Idle gestures are tuned to be **plainly visible within a few seconds** of watching — curious, snappy, alive (personality of motion only; not Sony IP art):

| Gesture | Behaviour |
|---------|-----------|
| Blink / double-blink | Sharp lid close; occasional double |
| Glance | Large L/R/up/down travel, brief hold, ease home |
| Scan | Horizontal sweep with light vertical wave |
| Saccade | Short micro-snap off-centre then home |
| Breath | Subtle ring scale pulse |

Amplitudes live in the `AMBIENT` constants at the top of `mascot.js`. Ambient off / Reduced Motion keep correct static-ish state geometry without sad grey Idle.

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

Settings → Appearance → force state dropdown + Blink / Glance / Scan. Forces visual state only — no mic, LLM, Maestro, or speech side effects. Preview should demo lively eyes without TTS.

## Eye ratio (operator lock 2026-12-13)

Reference: [`mascot-eye-ratio-ref.png`](mascot-eye-ratio-ref.png).

- Idle eyes are large horizontal rectangles (`eyeW≈0.36`, `eyeH≈0.16` of ring radius).
- Clear gap between eyes ≈ one eye width → `eyeGap ≈ 2× eyeW` (centre-to-centre).
- Do not shrink back to hairline/close-set eyes.

## Idle ring motion

Idle keeps a **slow continuous ring drift** (~16s/rev) so the gap never freezes as a letter C, plus a gentle breath between ambient eye gestures. Reduced Motion / unfocused still slow the drift.
