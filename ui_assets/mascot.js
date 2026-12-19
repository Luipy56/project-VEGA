/**
 * VEGA procedural header mascot — ring + rectangular eyes.
 * Geometry mirrors docs/mascot-base-geometry-4-states.png.
 * State priority mirrors mascot_state.py (unit-tested).
 *
 * Layers: Visual state → Behavior / Gaze / Blink → Pose compose → Canvas draw.
 */
(() => {
  "use strict";

  const STORAGE_KEY = "vega.mascot.prefs.v1";
  /** Header canvas CSS px — tuned for readable Astro Bot–like eyes. */
  const SIZE = 128;
  const DPR_CAP = 2;

  /** Gaze amplitudes as fraction of ring radius (safe silhouette bounds). */
  const GAZE = {
    maxX: 0.2,
    maxY: 0.1,
    saccadeMinMs: 60,
    saccadeMaxMs: 150,
    fixShort: [250, 500],
    fixNormal: [500, 1500],
    fixLong: [1500, 3000],
  };

  /** Independent blink timing (asymmetric close faster than open). */
  const BLINK = {
    closeMs: [50, 80],
    holdMs: [20, 50],
    openMs: [80, 150],
    gapMs: [3200, 7800],
    doubleChance: 0.08,
    observeGapMul: 1.45,
  };

  /** Ambient personality scheduler (significant gestures ~5–15 s apart). */
  const BEHAVIOR = {
    gapMs: [5000, 15000],
    settleMs: [3500, 7000],
    weights: [
      { id: "idle_relaxed", w: 40 },
      { id: "observing", w: 25 },
      { id: "attention_shift", w: 15 },
      { id: "curious", w: 10 },
      { id: "searching", w: 7 },
    ],
  };

  /** Subtle per-eye scale caps (never regress neutral proportions permanently). */
  const EXPR = {
    heightMin: 0.88,
    heightMax: 1.22,
    asymMax: 0.18,
    relaxMs: 280,
  };

  const STATE = {
    IDLE: "idle",
    LISTENING: "listening",
    THINKING: "thinking",
    SYNTHESIZING: "synthesizing",
    SPEAKING: "speaking",
    EXECUTING: "executing",
    DELEGATING: "delegating",
    SUCCESS: "success",
    CANCELLED: "cancelled",
    ERROR: "error",
    MUTED: "muted",
  };

  const PRIORITY = {
    [STATE.ERROR]: 100,
    [STATE.SUCCESS]: 90,
    [STATE.SPEAKING]: 80,
    /* Intentional cancel below Speaking so next-turn audio wins. */
    [STATE.CANCELLED]: 78,
    [STATE.SYNTHESIZING]: 75,
    [STATE.EXECUTING]: 70,
    [STATE.DELEGATING]: 60,
    [STATE.THINKING]: 50,
    [STATE.LISTENING]: 40,
    [STATE.MUTED]: 20,
    [STATE.IDLE]: 10,
  };

  const ORCH_IN_PROGRESS = new Set([
    "thinking",
    "retrieving",
    "finalizing",
    "generating",
  ]);
  const LISTEN_ACTIVE = new Set([
    "capturing",
    "speech",
    "wake",
    "transcribing",
    "loading_model",
    "processing",
  ]);
  const SPEECH_CAPTURE = new Set([
    "recording",
    "loading_whisper",
    "transcribing",
  ]);

  // Prefer CSS design tokens when available (GUI 3.0); RGB fallbacks match styles.css.
  function readCssRgb(varName, fallback) {
    try {
      const raw = getComputedStyle(document.documentElement)
        .getPropertyValue(varName)
        .trim();
      const hex = raw.startsWith("#") ? raw.slice(1) : "";
      if (hex.length === 6) {
        return {
          r: parseInt(hex.slice(0, 2), 16),
          g: parseInt(hex.slice(2, 4), 16),
          b: parseInt(hex.slice(4, 6), 16),
        };
      }
    } catch (_) {
      /* ignore */
    }
    return fallback;
  }

  // Clean cyan (Liquid Minimal / palette #38C3D6); Idle must not read grey/sad.
  const CYAN = readCssRgb("--vega-mascot", { r: 56, g: 195, b: 214 });
  const SUCCESS = readCssRgb("--ok", { r: 107, g: 169, b: 155 });
  const AMBER = readCssRgb("--warn", { r: 224, g: 179, b: 90 });
  const ERR = readCssRgb("--err", { r: 226, g: 117, b: 117 });

  function clamp(v, a, b) {
    return Math.max(a, Math.min(b, v));
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function easeOutCubic(t) {
    return 1 - Math.pow(1 - t, 3);
  }

  function easeInOutCubic(t) {
    return t < 0.5
      ? 4 * t * t * t
      : 1 - Math.pow(-2 * t + 2, 3) / 2;
  }

  function randRange(a, b, rng) {
    const r = rng ? rng() : Math.random();
    return a + r * (b - a);
  }

  function pickWeighted(items, rng) {
    const r = rng ? rng() : Math.random();
    let total = 0;
    for (const it of items) total += it.w;
    let acc = 0;
    const roll = r * total;
    for (const it of items) {
      acc += it.w;
      if (roll <= acc) return it.id;
    }
    return items[items.length - 1].id;
  }

  /** Clamp gaze offsets so eyes stay inside the ring silhouette. */
  function clampGaze(x, y, maxX, maxY) {
    const mx = maxX == null ? GAZE.maxX : maxX;
    const my = maxY == null ? GAZE.maxY : maxY;
    return { x: clamp(x, -mx, mx), y: clamp(y, -my, my) };
  }

  /** Saccade duration from normalised distance (frame-rate independent). */
  function saccadeDurationMs(dx, dy) {
    const dist = Math.sqrt(dx * dx + dy * dy);
    const t = clamp(dist / 0.28, 0, 1);
    return lerp(GAZE.saccadeMinMs, GAZE.saccadeMaxMs, t);
  }

  /**
   * Asymmetric blink envelope over normalised phase time u∈[0,1]
   * with close/hold/open weights (close faster than open).
   */
  function blinkEnvelope(u, closeW, holdW, openW) {
    const c = closeW || 0.32;
    const h = holdW || 0.14;
    const o = openW || 0.54;
    const sum = c + h + o;
    const cn = c / sum;
    const hn = h / sum;
    if (u <= 0) return 0;
    if (u >= 1) return 0;
    if (u < cn) return easeOutCubic(u / cn);
    if (u < cn + hn) return 1;
    return 1 - easeOutCubic((u - cn - hn) / (o / sum));
  }

  function clampEyeScales(leftH, rightH) {
    let lh = clamp(leftH, EXPR.heightMin, EXPR.heightMax);
    let rh = clamp(rightH, EXPR.heightMin, EXPR.heightMax);
    const asym = Math.abs(lh - rh);
    if (asym > EXPR.asymMax) {
      const mid = (lh + rh) * 0.5;
      if (lh > rh) {
        lh = mid + EXPR.asymMax * 0.5;
        rh = mid - EXPR.asymMax * 0.5;
      } else {
        rh = mid + EXPR.asymMax * 0.5;
        lh = mid - EXPR.asymMax * 0.5;
      }
    }
    return { leftH: lh, rightH: rh };
  }

  /** Compose final eye pose from gaze + expression + blink (pure). */
  function composeEyePose(gaze, expr, blinkAmt) {
    const g = clampGaze(gaze.x || 0, gaze.y || 0);
    const scales = clampEyeScales(expr.leftH || 1, expr.rightH || 1);
    const b = clamp(blinkAmt || 0, 0, 1);
    return {
      gazeX: g.x,
      gazeY: g.y,
      leftH: scales.leftH * (1 - b * 0.92),
      rightH: scales.rightH * (1 - b * 0.92),
      blink: b,
    };
  }

  function randomGazeTarget(rng, amplitude) {
    const dirs = [
      [1, 0],
      [-1, 0],
      [0.55, 0.7],
      [-0.55, 0.7],
      [0.7, -0.45],
      [-0.7, -0.45],
      [0.9, 0.35],
      [-0.9, 0.35],
      [0.35, -0.85],
      [-0.35, -0.85],
      [0.2, 0.15],
      [-0.25, -0.2],
    ];
    const d = dirs[Math.floor((rng ? rng() : Math.random()) * dirs.length)];
    const amp = amplitude == null ? 1 : amplitude;
    return clampGaze(d[0] * GAZE.maxX * amp, d[1] * GAZE.maxY * amp);
  }

  function loadPrefs() {
    const defaults = {
      enabled: true,
      ambient: true,
      reducedMotion: false,
    };
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return { ...defaults };
      return { ...defaults, ...JSON.parse(raw) };
    } catch (_) {
      return { ...defaults };
    }
  }

  function savePrefs(prefs) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
    } catch (_) {
      /* ignore quota */
    }
  }

  function osReducedMotion() {
    try {
      return !!(
        window.matchMedia &&
        window.matchMedia("(prefers-reduced-motion: reduce)").matches
      );
    } catch (_) {
      return false;
    }
  }

  function resolveState(signals) {
    const force = (signals.force_state || "").toLowerCase();
    if (force) return force;

    const candidates = [];
    const transient = (signals.transient || "").toLowerCase();
    if (
      transient === STATE.SUCCESS ||
      transient === STATE.ERROR ||
      transient === STATE.CANCELLED ||
      transient === "cancel"
    ) {
      candidates.push(transient === "cancel" ? STATE.CANCELLED : transient);
    }

    const outcome = (signals.outcome_state || "").toLowerCase();
    if (["error", "failed", "timeout"].includes(outcome)) {
      candidates.push(STATE.ERROR);
    } else if (["cancelled", "canceled"].includes(outcome)) {
      candidates.push(STATE.CANCELLED);
    } else if (
      ["completed", "success"].includes(outcome) &&
      signals.executed
    ) {
      candidates.push(STATE.SUCCESS);
    }

    // Actual playback always outranks overlapping synthesis (prefetch of N+1).
    if (signals.speaking_playback) candidates.push(STATE.SPEAKING);
    else if (signals.tts_synthesizing) candidates.push(STATE.SYNTHESIZING);

    const orch = (signals.orch_phase || "").toLowerCase();
    const resp = (signals.response_phase || "").toLowerCase();
    const inOrch = ORCH_IN_PROGRESS.has(orch) || ORCH_IN_PROGRESS.has(resp);
    const source = (signals.response_source || "").toLowerCase();

    if (signals.busy && source === "maestro") {
      candidates.push(STATE.DELEGATING);
    }

    if (signals.busy && signals.execute_mode && !inOrch) {
      candidates.push(STATE.EXECUTING);
    }

    if (signals.busy || inOrch) {
      candidates.push(STATE.THINKING);
    }

    const speech = (signals.speech_phase || "").toLowerCase();
    const always = (signals.always_phase || "").toLowerCase();
    const listening =
      SPEECH_CAPTURE.has(speech) ||
      !!signals.extended_capturing ||
      (!!signals.always_enabled && LISTEN_ACTIVE.has(always));
    if (listening) candidates.push(STATE.LISTENING);

    if (signals.muted && !candidates.length) {
      candidates.push(STATE.MUTED);
    }

    if (!candidates.length) return STATE.IDLE;
    return candidates.reduce((best, s) =>
      (PRIORITY[s] || 0) > (PRIORITY[best] || 0) ? s : best
    );
  }

  /** Target visual properties per state (eye/ring geometry). */
  function geometryFor(state) {
    // Eye fractions are of ring radius. eyeGap = centre-to-centre.
    // Operator ref: larger eyes; clear gap between eyes ≈ one eye width
    // → eyeGap ≈ 2 * eyeW. See docs/mascot-eye-ratio-ref.png.
    const base = {
      eyeW: 0.36,
      eyeH: 0.16,
      eyeY: 0.0,
      eyeGap: 0.72,
      eyeRadius: 0.045,
      ringThickness: 0.075,
      ringGap: 0.14,
      segments: 1,
      segmentGap: 0.08,
      rotationSpeed: 0,
      brightness: 0.82,
      color: CYAN,
      pulse: 0,
      speakAmp: 0,
    };
    switch (state) {
      case STATE.LISTENING:
        return {
          ...base,
          eyeW: 0.28,
          eyeH: 0.30,
          eyeGap: 0.58,
          brightness: 0.96,
          pulse: 0.08,
        };
      case STATE.SYNTHESIZING:
        // Hold processing geometry while TTS generates (before audible play).
      case STATE.THINKING:
        return {
          ...base,
          eyeW: 0.34,
          eyeH: 0.14,
          eyeGap: 0.70,
          segments: 8,
          segmentGap: 0.12,
          rotationSpeed: (Math.PI * 2) / 3.2,
          brightness: 0.92,
        };
      case STATE.SPEAKING:
        return {
          ...base,
          eyeW: 0.26,
          eyeH: 0.36,
          eyeGap: 0.56,
          segments: 3,
          segmentGap: 0.1,
          ringGap: 0.18,
          brightness: 0.98,
          speakAmp: 1,
          pulse: 0.12,
        };
      case STATE.EXECUTING:
        return {
          ...base,
          eyeW: 0.30,
          eyeH: 0.18,
          eyeGap: 0.62,
          segments: 4,
          segmentGap: 0.1,
          rotationSpeed: (Math.PI * 2) / 2.4,
          brightness: 1,
          pulse: 0.18,
        };
      case STATE.DELEGATING:
        return {
          ...base,
          eyeW: 0.32,
          eyeH: 0.15,
          eyeGap: 0.66,
          segments: 6,
          segmentGap: 0.14,
          rotationSpeed: (Math.PI * 2) / 4.5,
          brightness: 0.88,
          color: { r: 80, g: 200, b: 245 },
        };
      case STATE.SUCCESS:
        return {
          ...base,
          eyeW: 0.38,
          eyeH: 0.17,
          eyeGap: 0.74,
          brightness: 1,
          color: SUCCESS,
          pulse: 0.2,
        };
      case STATE.CANCELLED:
        return {
          ...base,
          eyeW: 0.34,
          eyeH: 0.14,
          eyeGap: 0.68,
          brightness: 1,
          color: AMBER,
          pulse: 0.35,
        };
      case STATE.ERROR:
        return {
          ...base,
          eyeW: 0.30,
          eyeH: 0.10,
          eyeGap: 0.62,
          eyeY: 0.04,
          ringGap: 0.22,
          brightness: 0.95,
          color: ERR,
          pulse: 0.15,
        };
      case STATE.MUTED:
        return {
          ...base,
          eyeW: 0.30,
          eyeH: 0.10,
          eyeGap: 0.62,
          brightness: 0.38,
          ringThickness: 0.05,
        };
      case STATE.IDLE:
        return {
          ...base,
          // Slow continuous drift — gap must move or Idle reads as a static "C".
          rotationSpeed: (Math.PI * 2) / 16,
        };
      default:
        return base;
    }
  }

  function createController(canvas) {
    const prefs = loadPrefs();
    if (osReducedMotion()) prefs.reducedMotion = true;

    const ctx = canvas.getContext("2d");
    let visible = true;
    let focused = document.hasFocus();
    let running = false;
    let raf = 0;
    let lastTs = 0;
    let fpsBudget = 1 / 30;

    let signals = {};
    let visualState = STATE.IDLE;
    let prevState = STATE.IDLE;
    let transitionT = 1;
    let fromGeo = geometryFor(STATE.IDLE);
    let toGeo = geometryFor(STATE.IDLE);
    let current = { ...toGeo };

    let ringAngle = 0;
    let breath = 0;
    let transientUntil = 0;
    let forceState = null;
    let speakPhase = 0;

    // --- Persistent gaze (no mandatory recenter) ---
    let gazeX = 0;
    let gazeY = 0;
    let gazeFromX = 0;
    let gazeFromY = 0;
    let gazeToX = 0;
    let gazeToY = 0;
    let gazePhase = "hold"; // hold | saccade
    let gazeT = 0;
    let gazeDur = 0;
    let gazeHoldUntil = 0;
    let gazeHoldAfter = null; // ms to fixate once saccade lands
    let gazeQueue = [];

    // --- Independent blink ---
    let blink = 0;
    let blinkPhase = "idle"; // idle | closing | closed | opening
    let blinkT = 0;
    let blinkClose = 60;
    let blinkHold = 30;
    let blinkOpen = 110;
    let blinkDoubleLeft = 0;
    let nextBlinkAt = performance.now() + randRange(BLINK.gapMs[0], BLINK.gapMs[1]);

    // --- Expression (per-eye height scale) ---
    let leftH = 1;
    let rightH = 1;
    let exprFromL = 1;
    let exprFromR = 1;
    let exprToL = 1;
    let exprToR = 1;
    let exprT = 1;
    let exprDur = EXPR.relaxMs;

    // --- Behavior scheduler ---
    let behaviorId = null;
    let behaviorT = 0;
    let behaviorDur = 0;
    let behaviorStep = 0;
    let nextBehaviorAt =
      performance.now() + randRange(BEHAVIOR.gapMs[0], BEHAVIOR.gapMs[1]);
    let lastConspicuous = null;
    let yielding = false;

    function behaviorGap() {
      return randRange(BEHAVIOR.gapMs[0], BEHAVIOR.gapMs[1]);
    }

    function behaviorSettle() {
      return randRange(BEHAVIOR.settleMs[0], BEHAVIOR.settleMs[1]);
    }

    function startSaccade(tx, ty, durMs, holdMsAfter) {
      const g = clampGaze(tx, ty);
      gazeFromX = gazeX;
      gazeFromY = gazeY;
      gazeToX = g.x;
      gazeToY = g.y;
      gazeDur = durMs != null ? durMs : saccadeDurationMs(g.x - gazeX, g.y - gazeY);
      gazeT = 0;
      gazePhase = "saccade";
      if (holdMsAfter != null) gazeHoldAfter = holdMsAfter;
    }

    function holdGaze(ms) {
      const hold = ms || randRange(GAZE.fixNormal[0], GAZE.fixNormal[1]);
      if (gazePhase === "saccade") {
        // Defer fixation until the saccade lands (do not cancel travel).
        gazeHoldAfter = hold;
        return;
      }
      gazePhase = "hold";
      gazeHoldUntil = performance.now() + hold;
    }

    function setExpression(lh, rh, durMs) {
      const s = clampEyeScales(lh, rh);
      exprFromL = leftH;
      exprFromR = rightH;
      exprToL = s.leftH;
      exprToR = s.rightH;
      exprDur = durMs != null ? durMs : EXPR.relaxMs;
      exprT = 0;
    }

    function enqueueTargets(targets) {
      gazeQueue = targets.slice();
    }

    function startBlink(doubleFollow) {
      if (blinkPhase !== "idle") return;
      blinkClose = randRange(BLINK.closeMs[0], BLINK.closeMs[1]);
      blinkHold = randRange(BLINK.holdMs[0], BLINK.holdMs[1]);
      blinkOpen = randRange(BLINK.openMs[0], BLINK.openMs[1]);
      blinkT = 0;
      blinkPhase = "closing";
      blinkDoubleLeft = doubleFollow ? 1 : 0;
    }

    function scheduleNextBlink(now, mul) {
      const m = mul || 1;
      nextBlinkAt =
        now +
        randRange(BLINK.gapMs[0], BLINK.gapMs[1]) * m +
        (blinkDoubleLeft ? randRange(80, 160) : 0);
    }

    function resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, DPR_CAP);
      canvas.width = Math.round(SIZE * dpr);
      canvas.height = Math.round(SIZE * dpr);
      canvas.style.width = `${SIZE}px`;
      canvas.style.height = `${SIZE}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function setPrefs(partial) {
      Object.assign(prefs, partial || {});
      savePrefs(prefs);
      applyVisibility();
      schedule();
    }

    function applyVisibility() {
      const on = !!prefs.enabled;
      canvas.hidden = !on;
      canvas.setAttribute("aria-hidden", on ? "false" : "true");
      if (!on) stopLoop();
      else schedule();
    }

    function reduced() {
      return !!prefs.reducedMotion || osReducedMotion();
    }

    function ambientAllowed() {
      return (
        !!prefs.ambient &&
        !reduced() &&
        focused &&
        visualState === STATE.IDLE &&
        !forceState
      );
    }

    function beginTransition(next) {
      if (next === visualState && transitionT >= 1) return;
      fromGeo = { ...current };
      toGeo = geometryFor(next);
      prevState = visualState;
      visualState = next;
      transitionT = 0;
      if (canvas.parentElement) {
        canvas.parentElement.dataset.mascotState = next;
      }
    }

    function computeState() {
      const now = performance.now();
      let transient = null;
      if (now < transientUntil && signals._transient) {
        transient = signals._transient;
      } else if (signals._transient && now >= transientUntil) {
        signals._transient = null;
      }

      const snap = {
        ...signals,
        force_state: forceState,
        transient,
        focused,
      };
      return resolveState(snap);
    }

    function cancelBehaviorSchedule(now) {
      behaviorId = null;
      behaviorT = 0;
      behaviorDur = 0;
      behaviorStep = 0;
      gazeQueue = [];
      gazePhase = "hold";
      nextBehaviorAt = (now || performance.now()) + behaviorSettle();
    }

    /** Soft interrupt: stop ambient plans; keep current pose for blend-out. */
    function interruptAmbient(soft) {
      cancelBehaviorSchedule();
      blinkPhase = "idle";
      blink = soft ? blink : 0;
      blinkDoubleLeft = 0;
      yielding = !!soft;
      if (!soft) {
        gazeX = 0;
        gazeY = 0;
        gazeToX = 0;
        gazeToY = 0;
        leftH = 1;
        rightH = 1;
        exprToL = 1;
        exprToR = 1;
        exprT = 1;
        breath = 0;
      } else {
        setExpression(1, 1, 220);
      }
    }

    function pickBehaviorId() {
      let id = pickWeighted(BEHAVIOR.weights);
      // Avoid immediate repeat of conspicuous gestures.
      if (id === lastConspicuous && id !== "idle_relaxed") {
        id = pickWeighted(BEHAVIOR.weights);
      }
      return id;
    }

    function beginBehavior(id, now) {
      behaviorId = id || pickBehaviorId();
      behaviorT = 0;
      behaviorStep = 0;
      lastConspicuous =
        behaviorId === "idle_relaxed" || behaviorId === "attention_shift"
          ? lastConspicuous
          : behaviorId;

      if (behaviorId === "idle_relaxed") {
        behaviorDur = randRange(1800, 4200);
        // Tiny optional micro-correction (~30%).
        if (Math.random() < 0.3) {
          const t = randomGazeTarget(null, 0.35);
          startSaccade(t.x, t.y);
        }
        holdGaze(behaviorDur);
      } else if (behaviorId === "observing") {
        const t = randomGazeTarget(null, 0.85);
        startSaccade(t.x, t.y);
        const fix = randRange(GAZE.fixLong[0], GAZE.fixLong[1]);
        behaviorDur = 180 + fix;
        holdGaze(fix);
        if (Math.random() < 0.35) setExpression(1.02, 1.08, 160);
      } else if (behaviorId === "attention_shift") {
        const t = randomGazeTarget(null, 0.55);
        startSaccade(t.x, t.y);
        const fix = randRange(GAZE.fixShort[0], GAZE.fixNormal[1] * 0.6);
        behaviorDur = 120 + fix;
        holdGaze(fix);
      } else if (behaviorId === "curious") {
        const t = randomGazeTarget(null, 0.9);
        startSaccade(t.x, t.y);
        const taller = Math.random() < 0.5;
        setExpression(taller ? 1.06 : 1.18, taller ? 1.18 : 1.06, 180);
        const fix = randRange(700, 1600);
        behaviorDur = 200 + fix + 280;
        holdGaze(fix);
      } else if (behaviorId === "searching") {
        const n = 3 + Math.floor(Math.random() * 2);
        const targets = [];
        for (let i = 0; i < n; i++) {
          targets.push({
            ...randomGazeTarget(null, 0.75 + Math.random() * 0.25),
            fixMs: randRange(GAZE.fixShort[0], GAZE.fixNormal[1]),
          });
        }
        enqueueTargets(targets);
        const first = gazeQueue.shift();
        startSaccade(first.x, first.y);
        holdGaze(first.fixMs);
        behaviorDur = 2800 + Math.random() * 1200;
      } else {
        // Fallback: natural blink only.
        startBlink(false);
        behaviorDur = 200;
        behaviorId = "blink_natural";
      }
    }

    function maybeStartBehavior(now) {
      if (!ambientAllowed() || yielding) return;
      if (behaviorId) return;
      if (now < nextBehaviorAt) return;
      beginBehavior(pickBehaviorId(), now);
    }

    function stepGaze(dt, now) {
      if (gazePhase === "saccade") {
        gazeT += dt * 1000;
        const u = clamp(gazeT / Math.max(1, gazeDur), 0, 1);
        const e = easeOutCubic(u);
        gazeX = lerp(gazeFromX, gazeToX, e);
        gazeY = lerp(gazeFromY, gazeToY, e);
        if (u >= 1) {
          gazeX = gazeToX;
          gazeY = gazeToY;
          gazePhase = "hold";
          const hold =
            gazeHoldAfter != null
              ? gazeHoldAfter
              : randRange(GAZE.fixShort[0], GAZE.fixNormal[0]);
          gazeHoldAfter = null;
          gazeHoldUntil = now + hold;
        }
        return;
      }
      // Fixation hold — optional micro-correction is rare and tiny.
      if (
        ambientAllowed() &&
        !behaviorId &&
        now > gazeHoldUntil &&
        Math.random() < 0.002
      ) {
        const t = clampGaze(
          gazeX + randRange(-0.02, 0.02),
          gazeY + randRange(-0.015, 0.015)
        );
        startSaccade(t.x, t.y, GAZE.saccadeMinMs);
      }
    }

    function stepBlink(dt, now) {
      if (!ambientAllowed() && blinkPhase === "idle") {
        blink = lerp(blink, 0, clamp(dt * 10, 0, 1));
        return;
      }

      if (blinkPhase === "idle") {
        blink = 0;
        if (ambientAllowed() && !yielding && now >= nextBlinkAt) {
          const dbl = Math.random() < BLINK.doubleChance;
          startBlink(dbl);
        }
        return;
      }

      blinkT += dt * 1000;
      if (blinkPhase === "closing") {
        const u = clamp(blinkT / blinkClose, 0, 1);
        blink = easeOutCubic(u);
        if (u >= 1) {
          blinkPhase = "closed";
          blinkT = 0;
          blink = 1;
        }
      } else if (blinkPhase === "closed") {
        blink = 1;
        if (blinkT >= blinkHold) {
          blinkPhase = "opening";
          blinkT = 0;
        }
      } else if (blinkPhase === "opening") {
        const u = clamp(blinkT / blinkOpen, 0, 1);
        blink = 1 - easeOutCubic(u);
        if (u >= 1) {
          blink = 0;
          if (blinkDoubleLeft > 0) {
            blinkDoubleLeft -= 1;
            blinkPhase = "closing";
            blinkT = 0;
            blinkClose = randRange(BLINK.closeMs[0], BLINK.closeMs[1]);
            blinkHold = randRange(BLINK.holdMs[0], BLINK.holdMs[1]);
            blinkOpen = randRange(BLINK.openMs[0], BLINK.openMs[1]);
          } else {
            blinkPhase = "idle";
            const mul =
              behaviorId === "observing" || behaviorId === "curious"
                ? BLINK.observeGapMul
                : 1;
            scheduleNextBlink(now, mul);
          }
        }
      }
    }

    function stepExpression(dt) {
      if (exprT < 1) {
        exprT = clamp(exprT + (dt * 1000) / Math.max(1, exprDur), 0, 1);
        const e = easeInOutCubic(exprT);
        leftH = lerp(exprFromL, exprToL, e);
        rightH = lerp(exprFromR, exprToR, e);
      } else {
        leftH = exprToL;
        rightH = exprToR;
      }
    }

    function stepBehavior(dt, now) {
      maybeStartBehavior(now);
      if (!behaviorId) return;

      behaviorT += dt * 1000;

      if (behaviorId === "searching") {
        if (gazePhase === "hold" && now >= gazeHoldUntil) {
          if (gazeQueue.length) {
            const next = gazeQueue.shift();
            startSaccade(next.x, next.y);
            holdGaze(next.fixMs);
          } else if (behaviorT >= behaviorDur) {
            // Stay where we are — no forced recenter.
            behaviorId = null;
            nextBehaviorAt = now + behaviorGap();
            setExpression(1, 1, 240);
          }
        }
        return;
      }

      if (behaviorId === "curious") {
        // After fixation window, relax expression but keep gaze.
        if (behaviorT > behaviorDur - 280 && exprToL !== 1) {
          setExpression(1, 1, 260);
        }
      }

      if (behaviorT >= behaviorDur && gazePhase !== "saccade") {
        if (behaviorId === "curious" || behaviorId === "observing") {
          setExpression(1, 1, 220);
        }
        behaviorId = null;
        nextBehaviorAt = now + behaviorGap();
      }
    }

    function stepAmbient(dt, now) {
      // Soft ring breath between gestures (independent of eyes).
      const period = 5.5;
      const target =
        Math.sin((now / 1000) * ((Math.PI * 2) / period)) * 0.045 * 0.65;
      breath = lerp(breath, target, clamp(dt * 3, 0, 1));

      stepGaze(dt, now);
      stepBlink(dt, now);
      stepExpression(dt);
      stepBehavior(dt, now);
    }

    function interpolateGeo(dt) {
      const dur = reduced() ? 0.12 : 0.22;
      if (transitionT < 1) {
        transitionT = clamp(transitionT + dt / dur, 0, 1);
      }
      const t = easeOutCubic(transitionT);
      const keys = Object.keys(toGeo);
      for (const k of keys) {
        const a = fromGeo[k];
        const b = toGeo[k];
        if (typeof a === "number" && typeof b === "number") {
          current[k] = lerp(a, b, t);
        } else if (k === "color") {
          current.color = {
            r: lerp(a.r, b.r, t),
            g: lerp(a.g, b.g, t),
            b: lerp(a.b, b.b, t),
          };
        } else {
          current[k] = t < 0.5 ? a : b;
        }
      }
      if (!focused) {
        current.brightness *= reduced() ? 0.35 : 0.45;
      }
    }

    function drawRing(cx, cy, radius, geo, color, alpha) {
      const thickness = radius * geo.ringThickness;
      const r = radius - thickness * 0.5;
      ctx.lineWidth = thickness;
      ctx.lineCap = "round";
      ctx.strokeStyle = `rgba(${color.r|0},${color.g|0},${color.b|0},${alpha})`;

      const segments = Math.max(1, Math.round(geo.segments));
      if (segments <= 1) {
        const gap = geo.ringGap * Math.PI * 2;
        const start = ringAngle + gap * 0.5;
        const end = ringAngle + Math.PI * 2 - gap * 0.5;
        ctx.beginPath();
        ctx.arc(cx, cy, r, start, end, false);
        ctx.stroke();
        return;
      }
      const total = Math.PI * 2;
      const gap = geo.segmentGap * (total / segments);
      const sweep = total / segments - gap;
      for (let i = 0; i < segments; i++) {
        const start = ringAngle + i * (total / segments) + gap * 0.5;
        ctx.beginPath();
        ctx.arc(cx, cy, r, start, start + sweep, false);
        ctx.stroke();
      }
    }

    function drawInstrumentation(cx, cy, radius, color, alpha) {
      const ticks = 64;
      const inner = radius + 7;
      ctx.save();
      ctx.strokeStyle = `rgba(${color.r|0},${color.g|0},${color.b|0},${alpha * 0.42})`;
      ctx.lineWidth = 1;
      for (let i = 0; i < ticks; i++) {
        const a = (i / ticks) * Math.PI * 2 - Math.PI / 2;
        const major = i % 8 === 0;
        const len = major ? 5.5 : 3;
        ctx.beginPath();
        ctx.moveTo(cx + Math.cos(a) * inner, cy + Math.sin(a) * inner);
        ctx.lineTo(cx + Math.cos(a) * (inner + len), cy + Math.sin(a) * (inner + len));
        ctx.stroke();
      }
      ctx.fillStyle = `rgba(${color.r|0},${color.g|0},${color.b|0},${alpha * 0.9})`;
      const mark = radius + 12.5;
      [[0, -1], [1, 0], [0, 1], [-1, 0]].forEach(([dx, dy]) => {
        ctx.beginPath();
        ctx.arc(cx + dx * mark, cy + dy * mark, 1.6, 0, Math.PI * 2);
        ctx.fill();
      });
      ctx.restore();
    }

    function drawEyes(cx, cy, radius, geo, color, alpha) {
      const pose = composeEyePose(
        { x: gazeX, y: gazeY },
        { leftH, rightH },
        blink
      );
      const eyeW = radius * geo.eyeW;
      let baseH = radius * geo.eyeH;
      if (geo.speakAmp > 0.01) {
        const amp = 0.55 + 0.45 * Math.abs(Math.sin(speakPhase));
        baseH *= lerp(0.75, 1.15, amp * geo.speakAmp);
      }
      const gap = radius * geo.eyeGap;
      const y = cy + radius * geo.eyeY + pose.gazeY * radius;
      const rad = Math.max(0.5, radius * geo.eyeRadius);
      ctx.fillStyle = `rgba(${color.r|0},${color.g|0},${color.b|0},${alpha})`;
      const leftX = cx - gap * 0.5 - eyeW * 0.5 + pose.gazeX * radius;
      const rightX = cx + gap * 0.5 - eyeW * 0.5 + pose.gazeX * radius;
      const leftEyeH = Math.max(0.6, baseH * pose.leftH);
      const rightEyeH = Math.max(0.6, baseH * pose.rightH);
      roundRect(leftX, y - leftEyeH * 0.5, eyeW, leftEyeH, rad);
      roundRect(rightX, y - rightEyeH * 0.5, eyeW, rightEyeH, rad);
    }

    function roundRect(x, y, w, h, r) {
      const rr = Math.min(r, w * 0.5, h * 0.5);
      ctx.beginPath();
      ctx.moveTo(x + rr, y);
      ctx.arcTo(x + w, y, x + w, y + h, rr);
      ctx.arcTo(x + w, y + h, x, y + h, rr);
      ctx.arcTo(x, y + h, x, y, rr);
      ctx.arcTo(x, y, x + w, y, rr);
      ctx.closePath();
      ctx.fill();
    }

    function paint() {
      const w = SIZE;
      const h = SIZE;
      ctx.clearRect(0, 0, w, h);
      if (!prefs.enabled) return;

      const cx = w * 0.5;
      const cy = h * 0.5;
      const scale = 1 + breath + (current.pulse || 0) * 0.5 * Math.sin(speakPhase * 0.7);
      const radius = (Math.min(w, h) * 0.36) * scale;
      const color = current.color || CYAN;
      const alpha = clamp(current.brightness, 0.12, 1);

      // Glow: none in Idle (clean geometry); bloom only for operational states.
      const glowForState =
        visualState === STATE.SPEAKING ||
        visualState === STATE.LISTENING ||
        visualState === STATE.THINKING ||
        visualState === STATE.EXECUTING ||
        visualState === STATE.DELEGATING ||
        visualState === STATE.SUCCESS ||
        visualState === STATE.CANCELLED ||
        visualState === STATE.ERROR;
      const glowBlur = glowForState ? 12 : 0;
      const glowAlpha = glowForState ? 0.45 * alpha : 0;
      if (glowBlur > 0 && alpha > 0.35) {
        ctx.save();
        ctx.shadowColor = `rgba(${color.r|0},${color.g|0},${color.b|0},${glowAlpha})`;
        ctx.shadowBlur = glowBlur;
        drawRing(cx, cy, radius, current, color, alpha * (glowForState ? 0.92 : 0.98));
        ctx.restore();
      } else {
        drawRing(cx, cy, radius, current, color, alpha);
      }
      drawInstrumentation(cx, cy, radius, color, alpha);
      // Eyes drawn in screen space (not rotating with ring).
      drawEyes(cx, cy, radius, current, color, alpha);
    }

    function frame(ts) {
      raf = 0;
      if (!running || !prefs.enabled || !visible) {
        running = false;
        return;
      }
      const dt = lastTs ? clamp((ts - lastTs) / 1000, 0, 0.05) : 0.016;
      lastTs = ts;

      const next = computeState();
      if (next !== visualState) {
        interruptAmbient(true);
        beginTransition(next);
      }

      const speedMul = focused && !reduced() ? 1 : 0.25;
      if (current.rotationSpeed) {
        ringAngle += current.rotationSpeed * dt * speedMul;
      }
      if (current.speakAmp > 0.01 || current.pulse > 0.01) {
        speakPhase += dt * (reduced() ? 4 : 9) * speedMul;
      }

      interpolateGeo(dt);
      if (ambientAllowed()) {
        yielding = false;
        stepAmbient(dt, ts);
      } else {
        // Soft yield from current pose — no snap to neutral.
        cancelBehaviorSchedule(ts);
        blinkPhase = "idle";
        blink = lerp(blink, 0, clamp(dt * 8, 0, 1));
        gazePhase = "hold";
        gazeX = lerp(gazeX, 0, clamp(dt * 5, 0, 1));
        gazeY = lerp(gazeY, 0, clamp(dt * 5, 0, 1));
        leftH = lerp(leftH, 1, clamp(dt * 6, 0, 1));
        rightH = lerp(rightH, 1, clamp(dt * 6, 0, 1));
        exprToL = 1;
        exprToR = 1;
        breath = lerp(breath, 0, clamp(dt * 4, 0, 1));
        if (Math.abs(gazeX) < 0.002 && Math.abs(gazeY) < 0.002) {
          gazeX = 0;
          gazeY = 0;
          yielding = false;
        }
      }

      paint();

      // Drop FPS when static / unfocused.
      // Only drop FPS when unfocused; focused Idle keeps ring drift smooth.
      const staticIdle =
        visualState === STATE.IDLE &&
        transitionT >= 1 &&
        !focused;
      fpsBudget = staticIdle ? 1 / 8 : focused ? 1 / 30 : 1 / 15;
      const delay = Math.max(0, fpsBudget * 1000 - 1);
      if (delay > 20) {
        setTimeout(() => {
          if (running) raf = requestAnimationFrame(frame);
        }, delay);
      } else {
        raf = requestAnimationFrame(frame);
      }
    }

    function startLoop() {
      if (running || !prefs.enabled || !visible) return;
      running = true;
      lastTs = 0;
      raf = requestAnimationFrame(frame);
    }

    function stopLoop() {
      running = false;
      if (raf) {
        cancelAnimationFrame(raf);
        raf = 0;
      }
    }

    function schedule() {
      if (prefs.enabled && visible) startLoop();
      else stopLoop();
    }

    function update(partial) {
      Object.assign(signals, partial || {});
      schedule();
    }

    function flash(kind, ms) {
      const k = String(kind || "").toLowerCase();
      let mapped = k;
      if (k === "cancel" || k === "canceled") mapped = STATE.CANCELLED;
      if (
        mapped !== STATE.SUCCESS &&
        mapped !== STATE.ERROR &&
        mapped !== STATE.CANCELLED
      ) {
        return;
      }
      signals._transient = mapped;
      const defaultMs =
        mapped === STATE.SUCCESS ? 700 : mapped === STATE.CANCELLED ? 600 : 800;
      transientUntil = performance.now() + (ms || defaultMs);
      interruptAmbient(true);
      schedule();
    }

    function setForceState(state) {
      forceState = state ? String(state).toLowerCase() : null;
      interruptAmbient(true);
      schedule();
    }

    function triggerGesture(kind) {
      if (!prefs.enabled) return;
      forceState = null;
      beginTransition(STATE.IDLE);
      yielding = false;
      const k = String(kind || "blink_natural").toLowerCase();
      const now = performance.now();

      if (k === "blink" || k === "blink_natural") {
        cancelBehaviorSchedule(now);
        startBlink(false);
        behaviorId = "blink_natural";
        behaviorDur = 220;
        behaviorT = 0;
      } else if (k === "doubleblink" || k === "double_blink" || k === "blink_double") {
        cancelBehaviorSchedule(now);
        startBlink(true);
        behaviorId = "blink_double";
        behaviorDur = 420;
        behaviorT = 0;
      } else if (
        k === "idle_relaxed" ||
        k === "observing" ||
        k === "curious" ||
        k === "searching" ||
        k === "attention_shift"
      ) {
        cancelBehaviorSchedule(now);
        beginBehavior(k, now);
      } else if (k === "glance" || k === "saccade") {
        // Compat aliases → attention_shift / observing.
        cancelBehaviorSchedule(now);
        beginBehavior(k === "saccade" ? "attention_shift" : "observing", now);
      } else if (k === "scan") {
        cancelBehaviorSchedule(now);
        beginBehavior("searching", now);
      } else {
        cancelBehaviorSchedule(now);
        startBlink(false);
      }
      nextBehaviorAt = now + behaviorGap();
      schedule();
    }

    function setFocused(next) {
      focused = !!next;
      if (!focused) interruptAmbient(true);
      schedule();
    }

    function setVisible(next) {
      visible = !!next;
      if (!visible) stopLoop();
      else schedule();
    }

    function destroy() {
      stopLoop();
      document.removeEventListener("visibilitychange", onVis);
      window.removeEventListener("focus", onFocus);
      window.removeEventListener("blur", onBlur);
    }

    function onVis() {
      setVisible(document.visibilityState !== "hidden");
    }
    function onFocus() {
      setFocused(true);
    }
    function onBlur() {
      setFocused(false);
    }

    document.addEventListener("visibilitychange", onVis);
    window.addEventListener("focus", onFocus);
    window.addEventListener("blur", onBlur);

    resize();
    beginTransition(STATE.IDLE);
    applyVisibility();
    paint();
    schedule();

    return {
      update,
      flash,
      setForceState,
      triggerGesture,
      setPrefs,
      getPrefs: () => ({ ...prefs }),
      getState: () => visualState,
      destroy,
      STATES: Object.values(STATE),
    };
  }

  function mount(root) {
    if (!root) return null;
    let canvas = root.querySelector("canvas.mascot-canvas");
    if (!canvas) {
      canvas = document.createElement("canvas");
      canvas.className = "mascot-canvas";
      canvas.setAttribute("role", "img");
      canvas.setAttribute("aria-label", "VEGA status mascot");
      root.appendChild(canvas);
    }
    return createController(canvas);
  }

  window.VegaMascot = {
    mount,
    resolveState,
    STATE,
    loadPrefs,
    savePrefs,
    // Pure helpers for unit tests / tuning.
    clampGaze,
    saccadeDurationMs,
    blinkEnvelope,
    clampEyeScales,
    composeEyePose,
    pickWeighted,
    GAZE,
    BLINK,
    BEHAVIOR,
    EXPR,
  };
})();
