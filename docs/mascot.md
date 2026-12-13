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

## Base geometries

- **Idle** — open ring with a gap; horizontal “resting” eyes; ambient blink/glance/scan/breath when focused.
- **Listening** — same ring; vertical square eyes; brighter.
- **Thinking** — segmented rotating ring; horizontal eyes.
- **Speaking** — three-segment ring; tall vertical eyes; amplitude pulse (preview or future TTS).

Variants: **Executing** (faster segments + pulse), **Delegating** (cooler segments), **Success** / **Error** (transient colour flash), **Muted** (dim Idle).

Eyes are drawn in screen space so they stay upright while the ring rotates.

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
- Canvas 42×42 CSS px, DPR capped at 2 → small GPU/CPU cost (soft glow skipped when unfocused / reduced motion).
- No GIF/video/network animation deps.

## Developer preview

Settings → Appearance → force state dropdown + Blink / Glance / Scan. Forces visual state only — no mic, LLM, Maestro, or speech side effects.
