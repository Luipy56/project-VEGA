# FEAT: VEGA — Interaction & Companion Window Modes

## 1. Objective

Introduce two presentation modes in the macOS Aqua application:

- **Interaction Mode:** the existing complete VEGA interface.
- **Companion Mode:** a compact desktop window containing only the animated mascot.

VEGA should be capable of remaining visible on the desktop while the user works with other applications, continuing to listen, think, speak, and execute authorized operations according to its existing configuration.

The transition between these modes must be procedural, smooth, and visually cohesive.

The application should appear to transform itself rather than switch between two independent windows.

## 2. Interaction Mode

Preserve the current VEGA GUI, including:

- Existing window layout.
- Animated mascot.
- Input controls.
- Conversation and response area.
- Operational indicators.
- Settings.
- Existing Molten Glass appearance.

Introduce a discreet control in the upper-right section of the interface to activate Companion Mode.

Use an appropriate collapse or minimize-style icon that cannot be confused with the native macOS minimize button.

Provide a tooltip: `Switch to Companion Mode`.

Do not redesign unrelated GUI components.

## 3. Companion Mode

Transform the existing window into a compact desktop companion.

### Visual requirements

- Only the animated mascot should remain visible.
- Hide the conversation, input controls, status text, settings, and other interface elements.
- Hide native window decorations where technically appropriate.
- Preserve the existing Molten Glass material and transparency.
- Use rounded window corners.
- Center the mascot vertically and horizontally.
- Increase the mascot's rendered size relative to Interaction Mode.
- Avoid excessive padding or unused space.

### Initial dimensions

| Property | Suggested value |
|---|---|
| Window width | 128 pt |
| Window height | 128 pt |
| Mascot scale | 130% of normal size |
| Window corner radius | 24–28 pt |
| Mascot alignment | Centered |

These values are initial visual targets. Adjust them according to the existing mascot dimensions and actual macOS rendering.

The window should remain compact while the mascot becomes slightly larger.

## 4. Procedural window transformation

This is the most important requirement.

Do not directly jump between two fixed window sizes.

Do not close the existing window and instantiate another one.

Implement an animated transformation of the actual native macOS window.

The transformation must coordinate:

- Native window width.
- Native window height.
- Window position.
- Content opacity.
- Mascot position.
- Mascot scale.
- Window corner radius, where supported.
- Window decorations, where supported.

### Interaction → Companion

The intended visual sequence is:

1. Nonessential GUI elements begin fading out.
2. The native window progressively contracts.
3. The mascot moves toward the center of the contracting window.
4. The mascot progressively increases in size.
5. The compact window settles into its final dimensions.
6. Only the mascot remains visible.

These animations should overlap naturally rather than execute as completely separate steps.

### Companion → Interaction

Perform the inverse transformation:

1. The native window progressively expands.
2. The mascot moves toward its original header position.
3. The mascot smoothly returns to its normal scale.
4. The interaction controls progressively reappear.
5. The full interface becomes interactive again.

### Initial animation timing

| Parameter | Suggested value |
|---|---|
| Total transition | 450–500 ms |
| Content fade | 120–200 ms |
| Native window interpolation | 450–500 ms |
| Mascot position interpolation | 450–500 ms |
| Mascot scale interpolation | 450–500 ms |
| Easing | Ease-out cubic or equivalent |

Use a shared normalized transition progress wherever practical.

Avoid independent animations drifting out of synchronization.

The result must feel similar to a polished native macOS window transformation.

## 5. Native Aqua implementation

Inspect the existing macOS application architecture before choosing the implementation.

The native window itself must resize.

Animating only the HTML, CSS, WebView, or canvas dimensions is insufficient.

If the current application exposes a native `NSWindow`, investigate appropriate AppKit mechanisms, including:

- `NSWindow.setFrame`
- `NSAnimationContext`
- Native window animator proxies.
- Frame interpolation.
- Window style masks.
- Native visual effect materials.

Documentation:

https://developer.apple.com/documentation/appkit/nswindow

https://developer.apple.com/documentation/appkit/nsanimationcontext

Use the simplest approach compatible with the existing Aqua implementation.

If native animations cannot provide sufficient synchronization with the mascot renderer, implement a lightweight transition coordinator that manages both native window geometry and frontend animation progress.

Do not introduce a new application framework.

## 6. Mascot continuity

The mascot must remain the same persistent character throughout the transformation.

Do not:

- Recreate the mascot renderer.
- Reset the animation clock.
- Restart ambient behavior.
- Reset the current gaze.
- Interrupt blinking.
- Reset ring rotation.
- Replace the mascot with a static image.
- Restart the operational visual state machine.

For example, if VEGA is speaking while entering Companion Mode, its speaking animation must continue uninterrupted throughout the resize.

The mascot's scale and position should be presentation-layer transformations independent of its existing personality and operational animation engine.

Preserve the Organic Motion & Personality architecture.

## 7. Companion interactions

### Restore Interaction Mode

Double-clicking the mascot should restore the complete interface using the animated expansion.

Provide an accessible alternative through the context menu and an appropriate keyboard action.

### Window dragging

Allow the user to reposition the compact window by dragging its background or mascot.

Distinguish dragging from clicking and double-clicking.

Do not accidentally expand the window when repositioning it.

### Context menu

Provide a native or visually integrated context menu with:

- Expand VEGA.
- Always on Top.
- Settings.
- Quit VEGA.

Selecting Settings should restore Interaction Mode and open the existing settings interface.

Keep the compact interface visually clean.

Do not permanently display additional buttons around the mascot.

## 8. Always on Top

Introduce an optional Always on Top preference for Companion Mode.

When enabled, VEGA should remain visible above ordinary application windows.

When disabled, VEGA should behave like a conventional desktop window.

Requirements:

- Persist the preference.
- Avoid stealing keyboard focus.
- Do not repeatedly activate the application.
- Do not unexpectedly cover macOS system dialogs.
- Preserve normal behavior across Spaces and multiple displays.

Always on Top must be independent of Always Listening.

Prefer disabling Always on Top by default unless the existing application has a different established convention.

## 9. Focus and background behavior

Presentation mode and application focus are independent concepts.

Companion Mode does not mean VEGA is sleeping, disabled, or disconnected.

While in Companion Mode, preserve all currently supported functionality:

- Always Listening.
- Wake-word detection.
- Speech transcription.
- Intent classification.
- LLM processing.
- Local action execution.
- Maestro delegation.
- TTS playback.
- Cancellation.
- Operational mascot states.

When an operation occurs, the mascot should immediately represent the corresponding state.

### Ambient personality

When Companion Mode is visible but unfocused:

- Allow occasional subtle gaze movements.
- Allow natural blinking.
- Allow infrequent curiosity or observation behaviors.
- Reduce ambient animation frequency relative to focused Interaction Mode.
- Preserve extended periods of stillness.

Companion Mode should feel alive without becoming distracting.

When the window is hidden, minimized, or otherwise not visible, avoid unnecessary rendering.

Do not modify microphone permissions, dictation focus requirements, or existing privacy guarantees to implement this behavior.

## 10. Window positioning and persistence

Persist appropriate presentation preferences:

- Last selected window mode.
- Interaction Mode window size.
- Interaction Mode window position.
- Companion Mode window position.
- Companion Mode Always on Top preference.

Entering Companion Mode should preserve spatial continuity wherever possible.

Avoid teleporting the window to an unrelated screen position during the transformation.

Returning to Interaction Mode should restore the appropriate full window dimensions.

Handle:

- Multiple displays.
- Different Retina scaling factors.
- Dock and menu bar boundaries.
- Disconnected monitors.
- Previously saved positions outside the current visible desktop.

Clamp the resulting window frame to a valid visible screen area.

## 11. Transition interruption handling

The transformation must support rapid user interaction.

If the user requests the opposite mode while a transition is already running:

- Begin from the current interpolated geometry.
- Reverse or redirect the transition smoothly.
- Do not snap to either endpoint.
- Do not create overlapping animation loops.
- Do not leave GUI components in partially hidden states.

Implement a dedicated presentation state machine where appropriate:

```text
INTERACTION
    |
    v
COLLAPSING
    |
    v
COMPANION
    |
    v
EXPANDING
    |
    v
INTERACTION
```

This state machine must remain independent of VEGA's operational state machine.

A window may be expanding while VEGA is listening, thinking, or speaking.

## 12. Accessibility

Preserve the existing Reduced Motion preference and respect the system preference where supported.

When Reduced Motion is enabled:

- Shorten or simplify the window transformation.
- Minimize nonessential movement.
- Preserve functional access to both modes.
- Maintain accurate operational feedback.

Provide accessible names for the mode-switching controls.

Ensure the user can always restore the complete interface without relying exclusively on mouse gestures.

## 13. Performance

The transformation should be visually smooth on the target macOS environment.

Requirements:

- Prefer display-synchronized rendering.
- Target 60 FPS during the transition where practical.
- Avoid rebuilding the GUI on every frame.
- Avoid recreating the WebView or canvas.
- Avoid blocking the main thread.
- Avoid interfering with concurrent STT or LLM processing.
- Avoid excessive native window frame updates when no transition is running.
- Clean up all animation callbacks and timers.

Measure the actual transition performance on macOS Aqua.

## 14. Development preview

Extend the existing GUI development preview with the following actions:

- Collapse to Companion Mode.
- Expand to Interaction Mode.
- Reverse an active transition.
- Slow-motion transition preview.
- Preview transitions while Listening.
- Preview transitions while Thinking.
- Preview transitions while Speaking.

Where practical, expose developer-only tuning parameters:

- Compact window dimensions.
- Transition duration.
- Easing curve.
- Mascot scale.
- Content fade timing.
- Window corner radius.

Reuse the production implementation rather than building an unrelated demonstration.

## 15. Acceptance criteria

The implementation is complete when:

- Both presentation modes are available.
- Companion Mode displays only the mascot.
- The mascot is slightly larger in Companion Mode.
- The actual native macOS window resizes progressively.
- The transformation is visually smooth and reversible.
- The mascot remains continuously animated throughout the transition.
- Existing operational state feedback remains accurate.
- No STT, TTS, LLM, or Maestro operations are interrupted.
- The compact window can be dragged.
- Double-clicking restores Interaction Mode.
- Always on Top is available as an optional preference.
- Window positions and presentation preferences are persisted.
- Rapid mode switching does not cause visual glitches.
- Reduced Motion remains supported.
- Existing GUI functionality remains intact.
- Manual visual validation has been completed on macOS Aqua.

## 16. Deliverables

Provide:

- Complete implementation.
- Relevant automated tests.
- Updated GUI documentation.
- Screenshots of both presentation modes.
- A recording demonstrating both transition directions.
- A recording demonstrating a transition during an active mascot animation.
- Performance measurements.
- Known limitations and architectural decisions.

Visual quality must be evaluated using actual recordings of the native Aqua application, not exclusively browser-based mockups.

## Final design direction

Interaction Mode is where the user works with VEGA.

Companion Mode is where VEGA lives alongside the user.

The transition should feel like the application is physically transforming itself, while the same living digital character remains present throughout the entire process.

Preserve VEGA's existing identity, personality, and operational behavior.