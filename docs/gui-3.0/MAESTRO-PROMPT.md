# FEAT / FIX: VEGA GUI 3.0 - Native Visual Refinement

## Objective

Refine the macOS Aqua GUI starting from v0.0.112 (or the current repository head). The existing UI works but looks visually cluttered. Fix the Companion Mode defects and introduce a coherent, restrained, professional macOS visual language. The attached mockups and palette define the visual direction; they are not production screenshots or a request to replace the application framework.

## Phase A - Companion Mode defects (priority P0)

The operator reports three defects in v0.0.112, visible in the supplied reference screenshots:

- The mascot does not appear centered within the actual usable compact window.
- A fragment of an obsolete/unusable button remains visible in the upper-right corner, and a title/header strip remains visible.
- The compact window cannot be dragged.

Inspect the current native window host, WebView/layout, transition coordinator, and mascot canvas. Establish the actual root causes; do not assume these defects are CSS-only.

Implement a dedicated compact presentation layout, not a cropped full layout. In the settled Companion state, remove all full-mode controls from layout, painting, hit testing, keyboard navigation and accessibility traversal. No title strip, buttons, text, duplicated logo, or clipped remnants should remain. Retain the single persistent mascot instance and center its actual circular geometry within the full usable compact surface, not the old header. Preserve its existing slightly enlarged scale (approximately 130% of Interaction Mode, subject to fit), proportions and safe padding. Account for native content insets, titlebar safe areas, canvas dimensions, Retina backing scale and any transparent padding. Do not recenter on the moving gap of the ring or on individual eye positions.

Make the entire compact surface, including the mascot, draggable using the appropriate native Aqua window drag mechanism. Distinguish drag from click/double-click; dragging must not expand the window or steal focus unnecessarily. Preserve the existing restore gesture/context menu and provide an accessible restore path. Test on a real Aqua session. Preserve optional Always on Top, screen clamping, and saved positions if already implemented.

Preserve the animated native resize in both directions. Coordinate native frame, mascot position/scale, content fading and chrome changes using a shared transition progress where practical. Do not recreate the window, WebView, or mascot renderer. No snapping, clipping, stale controls, or reset of gaze, blink, ring phase, operational state or speech. Rapid reversal must begin from the current interpolated frame. Preserve Reduced Motion behavior.

## Phase B - Interaction Mode visual refinement (priority P1)

Use `mockups/01-interaction-mode.png` as the primary layout reference. Preserve actual functions and data; mockup labels are illustrative.

- Remove redundant inner VEGA icon and wordmark. Keep one restrained native title and the mascot as the main visual identity.
- Move Companion Mode and Settings controls to a compact, unobtrusive upper-right toolbar. Use consistent native-style monochrome icons, accessible labels, adequate hit targets and tooltips. Do not duplicate or confuse macOS window controls.
- Make the mascot the centered visual focal point, with generous but not excessive breathing room.
- Use a single quiet, low-contrast surface for the command composer, with a thin border and clear focus indication. Integrate the Run/submit action into the composer as a compact arrow control; retain Enter behavior, accessible Run label, existing disabled/busy states and cancellation. Avoid changing command semantics.
- Keep Always Listening and Preview/Execute controls clearly accessible in one lightweight control row (wrap gracefully at narrow widths). Preserve explicit microphone and execution authorization indicators, selected state clarity, and safety semantics. Never imply that listening is active when it is off.
- Replace repetitive oversized bordered Last Action and VEGA Response cards with a clear response hierarchy: primary response content and a quieter last-action/status summary. Preserve important errors, confirmations and preview/execute outcomes in the primary surface when relevant. Move only verbose technical diagnostics into Details; do not hide safety-critical feedback.
- Eliminate redundant idle labels, heavy outlines, double borders, decorative bevels, excessive padding and unnecessary blank lower space. Use content-aware sizing or sensible minimum height; cap growth and allow scrolling for long responses. Avoid resizing the window on every streamed token.
- Keep Details collapsed by default if consistent with existing behavior. Put version metadata discreetly there or in the footer. Preserve all diagnostic content.
- Refine Settings and related UI using the same tokens, spacing, control treatments and typography; avoid unrelated functional refactors.

## Phase C - Design tokens and mascot finish (priority P1)

Use `palette.json`, `tokens.css`, and `mockups/03-design-system.png` as starting points. Maintain a dark native-feeling material rather than stacking translucent panels. Use SF Pro via the platform system font stack; do not bundle proprietary fonts. Use consistent spacing (4, 8, 12, 16, 24 pt), thin single borders, restrained shadows, neutral controls, and clear typography hierarchy. Cyan is primarily the mascot identity, not a universal decoration. Treat transparency as a material choice, not a requirement for every control. Respect contrast, keyboard focus, system accessibility preferences and legibility over different desktop backgrounds.

Use `mockups/04-mascot-finish.png` for the mascot treatment. Reduce the permanent glow substantially, especially in Idle. Use clean cyan geometry and reserve stronger glow for intentional operational reactions, if appropriate. Preserve the approved eye geometry, round-ended ring, current animation behaviors, state machine, audio-driven behavior and Organic Motion & Personality architecture. Do not redesign the mascot or replace procedural rendering with static assets.

The palette is a visual target, not a mandate to replace existing native material APIs with flat CSS colors. Adapt tokens to the actual Aqua host and WebView implementation.

## Validation and acceptance criteria

- Compact mode contains only a centered mascot; no residual chrome or controls at any settled size. Verify geometric centering to within 1 logical point where practical, excluding intentional eye movement and ring gap.
- Drag works from background and mascot; double-click/restore and context menu still work. Test dragging, rapid switching, both transition directions, multi-display bounds and Retina scale.
- No clipping or orphaned hit targets during or after transitions. Check reduced-motion mode and active Listening, Thinking and Speaking transitions.
- Interaction Mode has clear hierarchy, consistent typography, clean surfaces, and significantly less visual clutter. No functionality lost. Test empty, long response, error, busy, cancellation, preview and execution states; verify keyboard navigation and narrow-window behavior.
- Always Listening, permissions, preview/execute state and actual operational feedback remain correct. No changes to STT/TTS/LLM/Maestro logic, privacy guarantees or execution authorization.
- Measure actual native transition smoothness and resource overhead; avoid duplicate animation loops and renderer resets.
- Automated regression tests plus manual visual validation in a real macOS Aqua session are required. SSH-only or browser-only validation is insufficient for native dragging and window presentation. Report any unavailable checks explicitly; do not claim visual acceptance without evidence.

## Deliverables

1. Root cause analysis for each reported defect and implementation summary.
2. Working implementation, tests, and updated GUI documentation.
3. Before/after screenshots of both modes, plus recordings of native collapse/expand, dragging and active-state transitions.
4. Screenshots of representative response, error, and Settings states.
5. Performance measurements, deviations from the mockups, remaining limitations and any manual operator checks.

Prioritize Phase A first. Keep the visual redesign incremental and reviewable. Do not introduce heavy dependencies or redesign unrelated backend components. The final result should look like a deliberately designed macOS application, not a development dashboard inside a native window.
