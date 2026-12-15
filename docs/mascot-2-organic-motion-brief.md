# FEAT: VEGA Mascot 2.0 — Organic Motion & Personality

## 1. Context and objective

The animated VEGA mascot introduced in v0.0.77 is functionally successful.

The operator is satisfied with:

- The overall visual identity.
- The current eye dimensions and proportions.
- The circular outer ring.
- The mascot's placement within the GUI.
- The existing operational states.
- The transitions between operational states.

However, ambient animations, particularly eye movements and visual scanning, feel artificial and mechanical.

The objective of this task is to significantly improve the mascot's animation quality, naturalness, expressiveness, and perceived personality without redesigning its visual identity.

**We should stop animating an icon and start animating a character.**

VEGA should appear to observe, explore, react, and occasionally become curious about its surroundings.

The desired personality is calm, intelligent, observant, curious, and subtly playful.

## 2. Scope restrictions

Preserve the existing:

- Mascot geometry and visual identity.
- Eye dimensions, spacing, and resting proportions.
- Cyan color palette.
- Header placement and canvas dimensions.
- GUI layout.
- Operational state machine and priorities.
- Runtime integrations.
- Focus and visibility behavior.
- Accessibility preferences.
- Privacy guarantees.
- Local-first architecture.

Do not redesign the application or introduce unrelated changes.

Do not add eyebrows, pupils, a mouth, or other facial elements.

Do not introduce a new animation framework unless there is a compelling, documented technical justification.

The existing Canvas 2D renderer should be sufficient.

## 3. Existing implementation

Inspect the current repository, particularly:

- `ui_assets/mascot.js`
- `mascot_state.py`
- `ui_assets/app.js`
- `docs/mascot.md`
- `docs/mascot-base-geometry-4-states.png`
- `docs/mascot-eye-ratio-ref.png`
- Existing mascot tests and developer preview controls.

The v0.0.77 snapshot contains several areas that should be reviewed.

### 3.1. Continuous sinusoidal scanning

The current scan animation includes:

```javascript
glanceX = Math.sin(u * Math.PI * 2) * AMBIENT.scanX;
glanceY = Math.sin(u * Math.PI) * AMBIENT.scanY;
```

This creates a continuous oscillating trajectory.

The eyes appear to sweep mechanically across the available space rather than looking at specific objects or locations.

Replace this approach with intentional gaze targets, rapid transitions, and periods of visual fixation.

### 3.2. Predictable return to center

Existing gaze gestures tend to return the eyes to their original position as part of the same animation.

This makes movements repetitive and predictable.

Returning to the center should become a behavioral decision rather than a mandatory conclusion to every movement.

### 3.3. Shared eye geometry

Both eyes currently share most of their geometry and animation parameters.

Introduce independent eye transformations while preserving the operator-approved neutral eye proportions.

### 3.4. Animation cadence

Existing ambient timing includes:

```javascript
gapMinMs: 1600,
gapMaxMs: 4200,
settleMinMs: 2800,
settleMaxMs: 5200,
```

Review the effective gesture frequency and its interaction with the settle periods.

VEGA should not constantly perform conspicuous gestures simply to demonstrate that it is animated.

### 3.5. Frame scheduling and interruptions

Review:

- `stepAmbient()`
- `interruptAmbient()`
- `drawEyes()`
- `interpolateGeo()`
- `frame()`
- Existing `setTimeout()` and `requestAnimationFrame()` coordination.

Investigate possible frame-pacing irregularities and abrupt resets when gestures are interrupted.

Do not assume that increasing FPS alone will solve the perceived animation quality problem.

## 4. Research and animation references

Before implementing the new behavior system, study the following references.

### FluxGarage RoboEyes

https://github.com/FluxGarage/RoboEyes

Particularly relevant because it demonstrates how expressive robotic eyes can be implemented with extremely simple rectangular geometry.

Study:

- Independent eye dimensions.
- Eye positioning.
- Curiosity expressions.
- Blinking.
- Expression transitions.
- Asymmetric eye shapes.

Use this as a technical reference, not as a requirement to port the library.

### Anki Cozmo

Study the visual behavior and facial animations of Anki Cozmo.

https://www.youtube.com/results?search_query=Anki+Cozmo+character+animation+eyes

Pay particular attention to:

- Timing.
- Anticipation.
- Pauses.
- Curiosity.
- Attention shifts.
- Emotional expression using minimal facial geometry.

Cozmo is a strong reference for perceived personality rather than graphical complexity.

### Anki Vector

https://github.com/digital-dream-labs/vector-animations-build

Study the distinction between authored animation sequences and procedural behavior.

Investigate how these approaches can coexist to create a character that feels alive without relying exclusively on mathematical oscillations.

### Disney Research — Realistic and Interactive Robot Gaze

https://la.disneyresearch.com/publication/realistic-and-interactive-robot-gaze/

Study:

- Saccadic eye movements.
- Visual fixation.
- Attention targets.
- Gaze behavior.
- Perceived animacy.
- Behavioral transitions.

This is particularly relevant to solving VEGA's unnatural visual scanning behavior.

### Rive

https://rive.app/community/

Review interactive character animation examples, particularly minimalist robot faces and digital assistants.

Study the use of state machines, animation blending, procedural inputs, and character behavior.

### Animation principles

Review relevant traditional character animation principles:

- Timing and spacing.
- Slow in and slow out.
- Anticipation.
- Follow-through.
- Overlapping action.
- Secondary action.
- Squash and stretch.
- Appeal.

Apply these selectively and subtly.

VEGA must remain a minimalist technological entity, not become an exaggerated cartoon character.

Do not copy proprietary characters, graphical assets, or copyrighted animation sequences. Use the references to understand motion and behavior.

## 5. Proposed animation architecture

Separate operational state, animation behavior, and final rendered pose.

Suggested architecture:

```text
Application State
       |
       v
Visual State Machine
       |
       v
Personality / Behavior Controller
       |
       +-- Gaze Controller
       +-- Blink Controller
       +-- Expression Controller
       +-- Ambient Behavior Scheduler
       +-- Ring Animation Controller
       |
       v
Pose Composition & Animation Blending
       |
       v
Canvas Renderer
```

This is a conceptual architecture.

Adapt it to the existing repository without unnecessary abstraction or overengineering.

### Responsibilities

**Visual State Machine**

Determines what VEGA is actually doing.

**Behavior Controller**

Determines how VEGA behaves visually within the current operational state.

**Gaze Controller**

Manages where VEGA is looking and when attention shifts.

**Blink Controller**

Manages independent blinking behavior.

**Expression Controller**

Controls eye shape, asymmetry, and subtle emotional expressions.

**Pose Composition**

Combines compatible animation layers and produces the final renderable geometry.

**Renderer**

Draws the resulting pose without deciding character behavior.

## 6. Gaze system — Saccades and fixation

This is the highest-priority improvement.

Implement a procedural gaze controller based on discrete visual targets.

A gaze target may contain:

```javascript
{
    x: -0.15,
    y: -0.06,
    fixationMs: 850,
    transitionMs: 100,
    expression: "curious"
}
```

The exact representation is an implementation decision.

All coordinates should be relative to the mascot's geometry rather than absolute pixels.

### 6.1. Saccades

A saccade is a rapid movement from one visual target to another.

Requirements:

- Fast, deliberate transitions.
- Frame-rate-independent interpolation.
- Controlled easing.
- Duration influenced by movement distance.
- No unnecessary oscillation.
- No automatic return to the center.
- No overshoot by default.

Initial transition duration:

- Approximately 60–150 ms.
- Small movements may be faster.
- Large movements may take slightly longer.

These are initial tuning values, not strict requirements.

### 6.2. Fixation

After reaching a target, VEGA should remain looking at that target.

During fixation:

- Eye positions should remain mostly stable.
- Very subtle corrections may occasionally occur.
- Eye expression may change.
- Blinking may occur independently.
- The ring may continue its separate ambient behavior.

Suggested fixation duration:

- Short: 250–500 ms.
- Normal: 500–1,500 ms.
- Extended: 1,500–3,000 ms.

The majority of a visual search animation should consist of observing rather than traveling between targets.

### 6.3. Visual scanning

Replace the existing sinusoidal scan with a sequence of gaze targets.

Example:

```text
Rest
  |
  |  Rapid gaze shift
  v
Look upper-left
  |
  |  Observe for 700 ms
  v
Look right
  |
  |  Observe for 950 ms
  v
Look slightly downward
  |
  |  Observe for 450 ms
  v
Remain there or return naturally to center
```

Requirements:

- Multiple gaze targets.
- Variable fixation durations.
- Occasional diagonal movements.
- Occasional changes in expression.
- Optional independent blink.
- No mandatory symmetrical movement.
- No mandatory left-right-left pattern.
- No continuous pendulum-like sweep.

A scan should resemble a character investigating its surroundings.

Suggested total duration: approximately 2–4 seconds.

### 6.4. Persistent gaze

Allow VEGA to maintain its last gaze target after completing a gesture.

Subsequent behavior should start from the current rendered position.

For example, VEGA may look left, remain there, blink, and then look directly to the right.

It should not need to return to the center between these events.

### 6.5. Spatial constraints

Ensure that extreme gaze positions remain within the mascot's safe visual boundaries.

Eyes must never:

- Intersect the outer ring.
- Overlap each other.
- Become clipped.
- Break the recognizable neutral silhouette.

Validate these constraints during all combinations of gaze, expression, and operational state.

## 7. Independent eye animation

Extend the existing renderer to support independent eye poses.

Suggested properties:

```javascript
{
    leftEye: {
        offsetX: 0,
        offsetY: 0,
        widthScale: 1,
        heightScale: 1,
        cornerRadiusScale: 1
    },
    rightEye: {
        offsetX: 0,
        offsetY: 0,
        widthScale: 1,
        heightScale: 1,
        cornerRadiusScale: 1
    }
}
```

Preserve the existing approved neutral proportions.

Independent eye transformations should primarily be used for expressions and subtle secondary animation.

Normal gaze movements should generally move both eyes together.

Do not create uncontrolled independent gaze directions.

### 7.1. Curiosity

Example:

- Shift attention toward a gaze target.
- Slightly increase the height of one eye.
- Maintain the other eye near its neutral proportions.
- Hold the expression briefly.
- Relax gradually.

The expression should suggest interest or questioning.

### 7.2. Concentration

Example:

- Slightly reduce the height of both eyes.
- Keep gaze stable.
- Reduce unnecessary motion.

### 7.3. Surprise or sudden attention

Example:

- Rapidly increase the height of both eyes.
- Briefly suspend ambient motion.
- Perform a deliberate gaze shift or recenter.
- Gradually settle into the appropriate expression.

### 7.4. Relaxation

Example:

- Return eye geometry smoothly toward neutral proportions.
- Reduce expression intensity.
- Introduce a longer period of stillness.

### 7.5. Constraints

- Asymmetry must remain controlled.
- Eyes must remain recognizable as the existing VEGA eyes.
- Neutral proportions must not regress.
- Do not introduce permanent asymmetric geometry.
- Avoid excessive squash and stretch.

## 8. Independent blinking system

Blinking should no longer behave solely as one option within a generic ambient gesture selector.

Implement a dedicated blink controller.

A blink should be able to occur during compatible behaviors, including:

- Idle.
- Visual fixation.
- Curiosity.
- Observation.
- Gaze transitions, where visually appropriate.

### 8.1. Natural blink

Use an asymmetric animation sequence.

Suggested timing:

| Phase | Duration |
|---|---:|
| Closing | 50–80 ms |
| Closed hold | 20–50 ms |
| Reopening | 80–150 ms |

The closing movement should generally be faster than reopening.

Avoid using a single symmetrical waveform for the entire blink.

### 8.2. Double blink

Occasionally perform two natural blinks with a short, variable pause.

Double blinks should be uncommon.

### 8.3. Context-sensitive blinking

Blink frequency may vary depending on behavior.

For example:

- Relaxed Idle: normal occasional blinking.
- Curiosity: a blink before or after a gaze shift.
- Focused observation: less frequent blinking.
- Listening: reduced ambient distractions.
- Thinking: minimal optional blinking where compatible.
- Speaking: independent from speech modulation.

### 8.4. Randomized scheduling

Use natural variation rather than fixed periodic intervals.

Avoid consecutive blink patterns that appear accidental or excessively repetitive.

Support deterministic randomness for tests and development previews.

## 9. Behavior library

Introduce a small library of authored, procedural character behaviors.

Each behavior should describe intent, gaze targets, expressions, timing, and optional secondary actions.

Possible initial behaviors:

```text
idle_relaxed
idle_observing
idle_curious
idle_searching
idle_distracted
idle_refocusing
idle_sleepy

blink_natural
blink_double

attention_shift
wake_up
surprise
settle
```

The behavior names are illustrative.

### 9.1. Relaxed idle

VEGA remains still for an extended period.

Occasionally:

- Blinks.
- Makes a small gaze correction.
- Slightly changes eye expression.

This should be the most common behavior.

### 9.2. Observing

VEGA notices an imaginary point of interest.

- Short gaze shift.
- Extended fixation.
- Optional blink.
- Small expression change.
- Remain at the target or shift elsewhere.

### 9.3. Curious

VEGA appears interested in something.

- Gaze shift.
- Slight eye asymmetry.
- Meaningful pause.
- Optional secondary gaze adjustment.
- Gradual relaxation.

### 9.4. Searching

VEGA looks around its surroundings.

- Multiple discrete gaze targets.
- Variable fixations.
- Optional expression changes.
- No sinusoidal sweep.
- No forced return to center.

### 9.5. Distracted

VEGA briefly notices something outside its current attention.

- Quick lateral glance.
- Short hold.
- Return to the previous gaze target or another relevant target.

This behavior should be rare.

### 9.6. Refocusing

VEGA redirects attention toward the user.

- Rapid but smooth recentering.
- Slight increase in eye openness.
- Brief stabilization.

Useful when transitioning from ambient behavior into an actual operational state.

### 9.7. Sleepy

Optional, low-priority ambient behavior.

- Slightly relaxed eye height.
- Slower blink.
- Longer stillness.
- Return to normal when relevant interaction occurs.

This must not imply that VEGA has stopped listening or disabled any functionality.

Do not introduce this behavior if it could conflict with existing operational indicators.

## 10. Keyframe and sequence engine

Implement a lightweight mechanism for defining intentional animation sequences.

The system should support:

- Keyframes.
- Relative poses.
- Configurable easing.
- Holds.
- Sequential actions.
- Parallel compatible actions.
- Randomized durations.
- Interruptions.
- Animation blending.

Example conceptual behavior:

```javascript
const curiousObservation = {
    steps: [
        {
            duration: 100,
            gaze: { x: -0.18, y: -0.07 },
            easing: "saccade"
        },
        {
            duration: 180,
            expression: {
                leftEyeHeight: 1.12,
                rightEyeHeight: 1.45
            },
            easing: "easeOut"
        },
        {
            hold: [500, 1400]
        },
        {
            action: "optionalBlink"
        },
        {
            duration: 220,
            expression: "neutral",
            easing: "easeInOut"
        }
    ]
};
```

This is an illustrative schema, not a mandatory implementation.

Keyframe sequences must start from the current rendered pose where appropriate.

Avoid discontinuities caused by assuming every animation begins at the neutral pose.

Use procedural variation to prevent authored behaviors from appearing identical on every execution.

## 11. Ambient behavior scheduling

Implement a scheduler that gives VEGA a believable rhythm.

The objective is not maximum animation frequency.

The objective is convincing presence.

### Suggested initial behavior distribution

| Behavior | Relative weight |
|---|---:|
| Relaxed / still | 40% |
| Observing | 25% |
| Small attention shift | 15% |
| Curious | 10% |
| Searching | 7% |
| Distracted or unusual reaction | 3% |

Blinking is managed separately.

These weights are starting points for visual tuning.

### Scheduling requirements

- Introduce variable periods of inactivity.
- Avoid immediate repetition of conspicuous behaviors.
- Apply cooldowns to complex gestures.
- Support occasional longer periods of stillness.
- Avoid synchronizing unrelated animations unnecessarily.
- Avoid recognizable repeating loops.
- Do not force a new animation when nothing interesting should happen.

Suggested interval between significant ambient behaviors: approximately 5–15 seconds.

The scheduler may occasionally choose shorter or longer intervals.

VEGA should look alive even when performing no major gesture.

## 12. Outer ring behavior

Preserve the current ring geometry and operational meanings.

The ring represents system activity, while the eyes represent attention and personality.

### Idle

- Preserve the existing slow ring drift where appropriate.
- Use subtle brightness or scale breathing.
- Avoid making the ring appear like a loading spinner.
- Do not synchronize every eye movement with a ring movement.

### Listening

- Maintain the existing attentive geometry.
- Preserve audio-driven modulation if available.
- Avoid excessive animation that competes with the eyes.

### Thinking

- Preserve the segmented rotating ring.
- Maintain clear differentiation from Idle.

### Speaking

- Preserve the current speaking geometry and playback-driven activation rules.
- Improve visual modulation if necessary, without adding or changing the TTS engine.

### General principle

The eyes and ring should remain capable of independent animation.

They may occasionally coordinate during meaningful reactions, but they should not behave as a single rigid animated object.

## 13. Animation layering and conflict resolution

Define explicit composition rules.

Suggested layers:

```text
Operational base pose
    + Gaze offsets
    + Expression modifiers
    + Blink envelope
    + Transient reaction
    = Final rendered pose
```

Ring animation may use a separate composition path.

Requirements:

- Compatible layers can coexist.
- Incompatible layers are resolved deterministically.
- Blinking must not permanently modify eye geometry.
- Expressions must not override operational state semantics.
- Ambient behaviors must yield to higher-priority operations.
- Transient reactions must restore the current actual state.

Preserve the existing operational priority rules.

Do not allow personality animations to interfere with application-state accuracy.

## 14. Interruption and transition handling

Animations must be interruptible without visible snapping.

Example:

VEGA is looking to the left with an asymmetric curious expression when the wake word is detected.

Expected behavior:

1. Cancel further ambient behavior scheduling.
2. Transition from the current rendered pose.
3. Recenter or redirect attention smoothly.
4. Blend into Listening geometry.
5. Continue representing the actual operational state.

Do not reset gaze coordinates or eye dimensions instantly unless explicitly required for an immediate visual indication.

Review all transitions involving:

- Idle to Listening.
- Idle to Thinking.
- Thinking to Speaking.
- Listening to Thinking.
- Ambient behavior to Executing.
- Success and Error reactions.
- Cancellation.
- Focus loss.
- Focus restoration.
- Reduced Motion activation.

Use the current rendered pose as the source for transition blending.

## 15. Animation quality and frame pacing

Review the existing frame scheduler.

Consider using display-synchronized `requestAnimationFrame()` during visible active animations.

Suggested targets:

| Condition | Target |
|---|---:|
| Focused active gesture | Up to 60 FPS |
| Active operational animation | 30–60 FPS |
| Focused low-motion Idle | Adaptive |
| Unfocused | Reduced frequency |
| Hidden | No unnecessary rendering |
| Reduced Motion | Minimal rendering |

Requirements:

- Use elapsed time rather than frame counts.
- Maintain consistent animation duration across refresh rates.
- Avoid overlapping animation loops.
- Avoid accumulating timers.
- Avoid frame-pacing irregularities where possible.
- Prevent large visual jumps after tab or window suspension.
- Avoid unnecessary rendering while the final pose is unchanged.
- Preserve Retina rendering quality.
- Keep CPU and memory overhead low.

Do not introduce a permanently running high-frequency animation loop merely to reach 60 FPS.

Measure the actual results on macOS.

## 16. Developer animation laboratory

Extend the existing developer preview into a practical animation tuning environment.

The operator must be able to evaluate and refine the mascot without requiring actual microphone input, LLM processing, Maestro delegation, or speech playback.

### 16.1. Behavior preview

Expose individual controls for:

- Relaxed Idle.
- Natural blink.
- Double blink.
- Small saccade.
- Large gaze shift.
- Extended fixation.
- Observing.
- Curiosity.
- Searching.
- Distracted.
- Refocusing.
- Surprise.
- Existing operational states.

Include a random ambient behavior mode.

### 16.2. Playback controls

Where practical, provide:

- Play.
- Pause.
- Restart.
- Loop selected behavior.
- Animation speed multiplier.
- Slow-motion playback.

Suggested speed options:

```text
0.25x
0.5x
1.0x
1.5x
2.0x
```

Slow motion is particularly useful for identifying discontinuities and unnatural interpolation.

### 16.3. Live tuning

Expose developer-only controls for important parameters:

- Gaze transition speed.
- Gaze movement amplitude.
- Fixation duration.
- Blink speed.
- Gesture frequency.
- Expression intensity.
- Eye asymmetry intensity.
- Ring rotation speed.
- Breathing intensity.

Parameter changes should be previewable without restarting the application.

Keep this interface out of the normal user experience.

Avoid introducing unnecessary production settings.

### 16.4. Reproducible behavior

Support an optional random seed in the development environment.

This enables repeatable animation sequences for:

- Visual comparisons.
- Bug reproduction.
- Regression tests.
- Performance measurements.

### 16.5. Standalone preview

If practical, provide a lightweight standalone HTML development preview using the actual mascot renderer.

It should run without launching the complete VEGA application.

Do not duplicate the production animation implementation.

The standalone preview should reuse the same underlying animation engine.

This will allow rapid visual iteration independently of VEGA's backend.

## 17. Accessibility and operational correctness

Preserve existing preferences:

- Animated Mascot.
- Ambient Animations.
- Reduced Motion.

Requirements:

- Disabling Ambient Animations must disable personality gestures while preserving operational feedback.
- Disabling animation must preserve accurate static state geometry.
- Reduced Motion must minimize nonessential movement.
- Background activity must remain accurately represented.
- Preview operations must never appear as actual execution.
- Speaking must remain tied to real playback signals in production.
- Ambient behavior must not imply microphone activity, permissions, or capabilities that are not active.

Personality is a visual enhancement, not an authoritative application state.

## 18. Testing and validation

Add or update automated tests covering:

- Gaze target interpolation.
- Fixation duration.
- Frame-rate independence.
- Blink phase timing.
- Independent eye geometry.
- Safe gaze boundaries.
- Animation composition.
- Gesture interruptions.
- State transitions.
- Deterministic behavior scheduling.
- Focus and visibility behavior.
- Reduced Motion.
- Timer and animation-loop cleanup.
- Existing operational state priorities.

Verify that no regressions are introduced into `mascot_state.py` or existing application integrations.

### Manual visual validation

Visual validation is mandatory.

Observe VEGA during:

1. At least 60 seconds of uninterrupted Focused Idle.
2. Multiple visual scanning sequences.
3. Repeated curiosity and observation behaviors.
4. Natural and double blinking.
5. Rapid operational state changes.
6. Interruptions during complex ambient gestures.
7. Window focus changes.
8. Concurrent speech recognition or LLM processing.

Do not evaluate animation quality exclusively through unit tests.

A mathematically correct animation may still look unnatural.

### Before-and-after comparison

Capture representative recordings of:

- Existing v0.0.77 ambient behavior.
- Updated ambient behavior.
- Existing scanning behavior.
- Updated scanning behavior.
- Existing blinking.
- Updated blinking.
- Operational transitions.

Where practical, produce a side-by-side comparison.

The purpose is to allow the operator to judge the improvement visually.

## 19. Implementation strategy

### Phase A — Baseline and research

- Inspect the current implementation.
- Review the referenced projects and animation techniques.
- Capture the existing animation behavior.
- Identify the specific causes of mechanical motion.

### Phase B — Animation foundations

- Introduce a frame-rate-independent pose and interpolation model.
- Implement independent eye transformations.
- Implement a gaze controller.
- Implement an independent blink controller.
- Improve interruption handling.

### Phase C — Organic personality

- Implement fixation-based scanning.
- Implement persistent gaze.
- Add curiosity and observation expressions.
- Introduce the behavior library.
- Implement randomized behavior scheduling.

### Phase D — Development tools

- Extend the existing developer preview.
- Add individual behavior playback.
- Add live tuning and slow-motion controls.
- Add deterministic playback where practical.
- Provide a standalone preview if appropriate.

### Phase E — Visual polish

- Tune timing and spacing.
- Review motion at normal and reduced speeds.
- Reduce unnatural repetition.
- Verify operational state transitions.
- Measure performance.
- Complete regression testing.

Prioritize animation quality over the number of implemented behaviors.

A small collection of convincing animations is preferable to a large collection of mediocre animations.

## 20. Acceptance criteria

The implementation is successful when:

- VEGA's existing visual identity and approved eye proportions remain intact.
- Visual scanning no longer resembles a sinusoidal or pendulum-like movement.
- Gaze movements consist of deliberate shifts followed by convincing visual fixation.
- VEGA can maintain a gaze without automatically returning to center.
- Blinking appears natural and operates independently of compatible ambient behaviors.
- Independent eye transformations provide subtle expressiveness.
- Curiosity and observation behaviors communicate recognizable intent.
- Complex gestures occur occasionally rather than continuously.
- Ambient behavior does not appear excessively repetitive.
- Animation interruptions are visually smooth.
- Operational states remain accurate.
- Existing integrations and accessibility settings remain functional.
- The mascot remains lightweight and responsive.
- Individual animations can be inspected and tuned through developer tools.
- Before-and-after recordings demonstrate a meaningful visual improvement.
- The operator can review and approve the final motion quality.

## 21. Deliverables

Provide:

- Complete implementation.
- Updated mascot animation architecture.
- Relevant automated tests.
- Updated developer preview.
- Standalone preview, if practical.
- Updated `docs/mascot.md`.
- Centralized animation tuning parameters.
- Research summary explaining which techniques were adopted.
- Before-and-after animation recordings.
- Performance measurements.
- Known limitations and outstanding issues.
- A ZIP archive containing the updated mascot code, documentation, relevant assets, and preview files.

Keep the implementation suitable for further visual iteration.

## Final design direction

VEGA is not a loading indicator.

VEGA is not a static logo with randomized mathematical transformations.

VEGA is a minimalist digital character whose eyes communicate attention, curiosity, awareness, and personality.

The desired result is a mascot that appears to have its own intentions, even when it is simply waiting for the user.

**Do not animate movement for its own sake. Animate behavior.**