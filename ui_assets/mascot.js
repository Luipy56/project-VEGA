/**
 * VEGA procedural header mascot — ring + rectangular eyes.
 * Geometry mirrors docs/mascot-base-geometry-4-states.png.
 * State priority mirrors mascot_state.py (unit-tested).
 */
(() => {
  "use strict";

  const STORAGE_KEY = "vega.mascot.prefs.v1";
  /** Header canvas CSS px — tuned for readable Astro Bot–like eyes. */
  const SIZE = 128;
  const DPR_CAP = 2;

  /** Ambient eye personality (amplitudes as fraction of ring radius). */
  const AMBIENT = {
    glanceX: 0.18,
    glanceY: 0.1,
    scanX: 0.22,
    scanY: 0.09,
    saccadeX: 0.16,
    saccadeY: 0.08,
    breath: 0.045,
    gapMinMs: 1600,
    gapMaxMs: 4200,
    settleMinMs: 2800,
    settleMaxMs: 5200,
  };

  const STATE = {
    IDLE: "idle",
    LISTENING: "listening",
    THINKING: "thinking",
    SPEAKING: "speaking",
    EXECUTING: "executing",
    DELEGATING: "delegating",
    SUCCESS: "success",
    ERROR: "error",
    MUTED: "muted",
  };

  const PRIORITY = {
    [STATE.ERROR]: 100,
    [STATE.SUCCESS]: 90,
    [STATE.SPEAKING]: 80,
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

  // Vivid high-chroma cyan (Idle must not read grey/sad).
  const CYAN = { r: 20, g: 230, b: 255 };
  const SUCCESS = { r: 61, g: 214, b: 140 };
  const ERR = { r: 226, g: 117, b: 117 };

  function clamp(v, a, b) {
    return Math.max(a, Math.min(b, v));
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function easeOutCubic(t) {
    return 1 - Math.pow(1 - t, 3);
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
    if (transient === STATE.SUCCESS || transient === STATE.ERROR) {
      candidates.push(transient);
    }

    const outcome = (signals.outcome_state || "").toLowerCase();
    if (["error", "failed", "cancelled", "timeout"].includes(outcome)) {
      candidates.push(STATE.ERROR);
    } else if (
      ["completed", "success"].includes(outcome) &&
      signals.executed
    ) {
      candidates.push(STATE.SUCCESS);
    }

    if (signals.speaking_playback) candidates.push(STATE.SPEAKING);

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
    let glanceX = 0;
    let glanceY = 0;
    let glanceTargetX = 0;
    let glanceTargetY = 0;
    let blink = 0;
    let nextAmbientAt =
      performance.now() + AMBIENT.gapMinMs + Math.random() * (AMBIENT.gapMaxMs - AMBIENT.gapMinMs);
    let ambientKind = null;
    let ambientT = 0;
    let ambientDur = 0;
    let transientUntil = 0;
    let forceState = null;
    let speakPhase = 0;

    function ambientGap() {
      return (
        AMBIENT.gapMinMs + Math.random() * (AMBIENT.gapMaxMs - AMBIENT.gapMinMs)
      );
    }

    function ambientSettle() {
      return (
        AMBIENT.settleMinMs +
        Math.random() * (AMBIENT.settleMaxMs - AMBIENT.settleMinMs)
      );
    }

    function pickGlanceTarget() {
      // L / R / up / down / diagonals — readable travel, then return to centre.
      const dirs = [
        [1, 0],
        [-1, 0],
        [0.55, 0.7],
        [-0.55, 0.7],
        [0.7, -0.45],
        [-0.7, -0.45],
        [0.9, 0.35],
        [-0.9, 0.35],
      ];
      const d = dirs[Math.floor(Math.random() * dirs.length)];
      glanceTargetX = d[0] * AMBIENT.glanceX;
      glanceTargetY = d[1] * AMBIENT.glanceY;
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

    function maybeStartAmbient(now) {
      if (!ambientAllowed()) {
        ambientKind = null;
        return;
      }
      if (ambientKind) return;
      if (now < nextAmbientAt) return;
      // Weighted toward visible blinks / glances (Astro Bot energy).
      const kinds = [
        "blink",
        "blink",
        "doubleBlink",
        "glance",
        "glance",
        "glance",
        "scan",
        "saccade",
        "breath",
      ];
      ambientKind = kinds[Math.floor(Math.random() * kinds.length)];
      ambientT = 0;
      if (ambientKind === "blink") ambientDur = 120 + Math.random() * 50;
      else if (ambientKind === "doubleBlink") ambientDur = 320 + Math.random() * 80;
      else if (ambientKind === "glance") {
        pickGlanceTarget();
        ambientDur = 480 + Math.random() * 220;
      } else if (ambientKind === "scan") {
        ambientDur = 780 + Math.random() * 320;
      } else if (ambientKind === "saccade") {
        pickGlanceTarget();
        glanceTargetX *= AMBIENT.saccadeX / AMBIENT.glanceX;
        glanceTargetY *= AMBIENT.saccadeY / AMBIENT.glanceY;
        ambientDur = 220 + Math.random() * 100;
      } else ambientDur = 1400 + Math.random() * 500;
    }

    function interruptAmbient() {
      ambientKind = null;
      ambientT = 0;
      blink = 0;
      glanceX = 0;
      glanceY = 0;
      glanceTargetX = 0;
      glanceTargetY = 0;
      nextAmbientAt = performance.now() + ambientSettle();
    }

    function blinkEnvelope(u) {
      // Sharp close / open — snappy, readable.
      if (u < 0.45) return easeOutCubic(u / 0.45);
      return 1 - easeOutCubic((u - 0.45) / 0.55);
    }

    function stepAmbient(dt, now) {
      maybeStartAmbient(now);
      if (!ambientKind) {
        // Keep a gentle live breath between gestures (Idle ring+scale).
        const period = 5.5; // seconds
        const target =
          Math.sin((now / 1000) * ((Math.PI * 2) / period)) * AMBIENT.breath * 0.65;
        breath = lerp(breath, target, clamp(dt * 3, 0, 1));
        return;
      }
      ambientT += dt * 1000;
      const u = clamp(ambientT / ambientDur, 0, 1);
      if (ambientKind === "blink") {
        blink = blinkEnvelope(u);
      } else if (ambientKind === "doubleBlink") {
        // Two quick blinks back-to-back.
        if (u < 0.42) blink = blinkEnvelope(u / 0.42);
        else if (u < 0.55) blink = 0;
        else blink = blinkEnvelope((u - 0.55) / 0.45);
      } else if (ambientKind === "glance") {
        // Ease out to target, hold, ease back — character glance.
        let amp;
        if (u < 0.28) amp = easeOutCubic(u / 0.28);
        else if (u < 0.62) amp = 1;
        else amp = 1 - easeOutCubic((u - 0.62) / 0.38);
        glanceX = glanceTargetX * amp;
        glanceY = glanceTargetY * amp;
        blink = 0;
      } else if (ambientKind === "scan") {
        glanceX = Math.sin(u * Math.PI * 2) * AMBIENT.scanX;
        glanceY = Math.sin(u * Math.PI) * AMBIENT.scanY;
      } else if (ambientKind === "saccade") {
        // Micro-saccade: snap out, tiny hold, snap home.
        let amp;
        if (u < 0.3) amp = easeOutCubic(u / 0.3);
        else if (u < 0.55) amp = 1;
        else amp = 1 - easeOutCubic((u - 0.55) / 0.45);
        glanceX = glanceTargetX * amp;
        glanceY = glanceTargetY * amp;
      } else if (ambientKind === "breath") {
        breath = Math.sin(u * Math.PI) * AMBIENT.breath;
      }
      if (u >= 1) {
        ambientKind = null;
        blink = 0;
        glanceX = 0;
        glanceY = 0;
        glanceTargetX = 0;
        glanceTargetY = 0;
        nextAmbientAt = now + ambientGap();
      }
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

    function drawEyes(cx, cy, radius, geo, color, alpha) {
      const eyeW = radius * geo.eyeW;
      let eyeH = radius * geo.eyeH;
      if (geo.speakAmp > 0.01) {
        const amp = 0.55 + 0.45 * Math.abs(Math.sin(speakPhase));
        eyeH *= lerp(0.75, 1.15, amp * geo.speakAmp);
      }
      const blinkScale = 1 - clamp(blink, 0, 1) * 0.92;
      eyeH *= blinkScale;
      const gap = radius * geo.eyeGap;
      const y = cy + radius * geo.eyeY + glanceY * radius;
      const rad = Math.max(0.5, radius * geo.eyeRadius);
      ctx.fillStyle = `rgba(${color.r|0},${color.g|0},${color.b|0},${alpha})`;
      const leftX = cx - gap * 0.5 - eyeW * 0.5 + glanceX * radius;
      const rightX = cx + gap * 0.5 - eyeW * 0.5 + glanceX * radius;
      roundRect(leftX, y - eyeH * 0.5, eyeW, Math.max(0.6, eyeH), rad);
      roundRect(rightX, y - eyeH * 0.5, eyeW, Math.max(0.6, eyeH), rad);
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
      const radius = (Math.min(w, h) * 0.42) * scale;
      const color = current.color || CYAN;
      const alpha = clamp(current.brightness, 0.12, 1);

      // Soft glow (cheap; skipped when unfocused / reduced).
      if (focused && !reduced() && alpha > 0.45) {
        ctx.save();
        ctx.shadowColor = `rgba(${color.r|0},${color.g|0},${color.b|0},${0.5 * alpha})`;
        ctx.shadowBlur = 14;
        drawRing(cx, cy, radius, current, color, alpha * 0.9);
        ctx.restore();
      } else {
        drawRing(cx, cy, radius, current, color, alpha);
      }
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
        interruptAmbient();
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
      if (ambientAllowed()) stepAmbient(dt, ts);
      else {
        blink = lerp(blink, 0, clamp(dt * 8, 0, 1));
        glanceX = lerp(glanceX, 0, clamp(dt * 6, 0, 1));
        glanceY = lerp(glanceY, 0, clamp(dt * 6, 0, 1));
        breath = lerp(breath, 0, clamp(dt * 4, 0, 1));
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
      // Auto-transient on outcome edges handled by app.js via flash().
      schedule();
    }

    function flash(kind, ms) {
      const k = String(kind || "").toLowerCase();
      if (k !== STATE.SUCCESS && k !== STATE.ERROR) return;
      signals._transient = k;
      transientUntil = performance.now() + (ms || (k === STATE.SUCCESS ? 700 : 800));
      interruptAmbient();
      schedule();
    }

    function setForceState(state) {
      forceState = state ? String(state).toLowerCase() : null;
      interruptAmbient();
      schedule();
    }

    function triggerGesture(kind) {
      if (!prefs.enabled) return;
      forceState = null;
      beginTransition(STATE.IDLE);
      ambientKind = kind || "blink";
      ambientT = 0;
      if (ambientKind === "glance" || ambientKind === "saccade") {
        pickGlanceTarget();
        if (ambientKind === "saccade") {
          glanceTargetX *= AMBIENT.saccadeX / AMBIENT.glanceX;
          glanceTargetY *= AMBIENT.saccadeY / AMBIENT.glanceY;
        }
      }
      ambientDur =
        ambientKind === "blink"
          ? 140
          : ambientKind === "doubleBlink"
            ? 360
            : ambientKind === "glance"
              ? 560
              : ambientKind === "saccade"
                ? 260
                : ambientKind === "scan"
                  ? 900
                  : 1500;
      schedule();
    }

    function setFocused(next) {
      focused = !!next;
      if (!focused) interruptAmbient();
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
  };
})();
