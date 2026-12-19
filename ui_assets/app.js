
  // Model startup readiness (0.0.119): mascot Processing + Preparing systems...
  const modelStartup = {
    timer: null,
    async refresh() {
      try {
        if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.model_startup_status) return;
        const st = await window.pywebview.api.model_startup_status();
        const el = document.getElementById("model-startup-banner");
        if (typeof window.__vegaModelStartupUI === "function") {
          try { window.__vegaModelStartupUI(st); } catch (e) {}
        }
        if (!el) return;
        const phase = (st && st.phase) || "pending";
        const engines = (st && st.engines) || {};
        const parts = Object.keys(engines).map((k) => {
          const e = engines[k] || {};
          return k + ":" + (e.status || "?");
        });
        if (phase === "ready") {
          el.hidden = true;
          el.textContent = "";
          if (modelStartup.timer) { clearInterval(modelStartup.timer); modelStartup.timer = null; }
          return;
        }
        el.hidden = false;
        el.textContent = parts.join(" · ") || ("Models " + phase);
        if (phase === "failed") {
          el.textContent += " (tap to retry)";
          el.onclick = async () => {
            try { await window.pywebview.api.model_startup_retry(); } catch (e) {}
            modelStartup.refresh();
          };
        }
      } catch (e) {}
    },
    start() {
      this.refresh();
      this.timer = setInterval(() => this.refresh(), 1500);
    }
  };

(() => {
  "use strict";

  const DICTATION_SETTLE_MS = 280;
  const MODE_DICTATION = "macos_dictation";
  const MODE_WHISPER = "mlx_whisper";

  const INTENT_LABELS = {
    unsupported_app: "Unsupported app",
    unsupported_intent: "Unsupported command",
    low_confidence: "Low confidence",
    chrome_open: "Open Chrome",
    chrome_new_window: "New Chrome window",
    terminal_open: "Open Terminal",
    terminal_new_window: "New Terminal window",
    finder_open: "Open Finder",
    volume_up: "Volume up",
    volume_down: "Volume down",
    volume_mute: "Mute volume",
    unknown: "Unknown",
    meta_or_negation: "Not actionable",
    context_reminder: "Context reminder",
    vema_task: "Maestro task",
  };

  const RESPONSE_PHASE_LABELS = {
    idle: "Idle",
    thinking: "Thinking",
    acknowledging: "Working",
    streaming: "Responding",
    tool: "Working with Maestro",
    retrieving: "Retrieving context",
    finalizing: "Finalizing",
    generating: "Thinking", // legacy alias
    completed: "Completed",
    failed: "Failed",
    cancelled: "Cancelled",
    timeout: "Timeout",
  };

  const RESPONSE_PHASE_PLACEHOLDERS = {
    thinking: "Thinking…",
    acknowledging: "Working…",
    streaming: "Responding…",
    tool: "Working with Maestro…",
    retrieving: "Retrieving additional context…",
    finalizing: "Finalizing…",
    generating: "Thinking…",
  };

  const RESPONSE_IN_PROGRESS = new Set([
    "thinking",
    "acknowledging",
    "streaming",
    "tool",
    "retrieving",
    "finalizing",
    "generating",
  ]);

  const els = {
    command: document.getElementById("command"),
    liveTranscript: document.getElementById("live-transcript"),
    liveTranscriptText: document.getElementById("live-transcript-text"),
    liveTranscriptKicker: document.getElementById("live-transcript-kicker"),
    extendedCapture: document.getElementById("extended-capture"),
    extendedPill: document.getElementById("extended-pill"),
    extendedTimer: document.getElementById("extended-timer"),
    extendedText: document.getElementById("extended-text"),
    extendedPartial: document.getElementById("extended-partial"),
    extendedError: document.getElementById("extended-error"),
    extendedSendBtn: document.getElementById("extended-send-btn"),
    extendedCancelBtn: document.getElementById("extended-cancel-btn"),
    runBtn: document.getElementById("run-btn"),
    cancelBtn: document.getElementById("cancel-btn"),
    queuePanel: document.getElementById("queue-panel"),
    queueCount: document.getElementById("queue-count"),
    queueActive: document.getElementById("queue-active"),
    queueList: document.getElementById("queue-list"),
    execute: document.getElementById("execute"),
    statusDot: document.getElementById("status-dot"),
    statusLabel: document.getElementById("status-label"),
    modePill: document.getElementById("mode-pill"),
    appVersion: document.getElementById("app-version"),
    dVersion: document.getElementById("d-version"),
    resultBadge: document.getElementById("result-badge"),
    resultAction: document.getElementById("result-action"),
    resultDetail: document.getElementById("result-detail"),
    vemaConfirmBar: document.getElementById("vema-confirm-bar"),
    vemaCandidates: document.getElementById("vema-candidates"),
    vemaConfirmBtn: document.getElementById("vema-confirm-btn"),
    vemaRejectBtn: document.getElementById("vema-reject-btn"),
    resultCommand: document.getElementById("result-command"),
    responsePanel: document.getElementById("response-panel"),
    responseBadge: document.getElementById("response-badge"),
    responseSource: document.getElementById("response-source"),
    responseBody: document.getElementById("response-body"),
    dLlm: document.getElementById("d-llm"),
    dLlmMs: document.getElementById("d-llm-ms"),
    settingsBtn: document.getElementById("settings-btn"),
    companionBtn: document.getElementById("companion-btn"),
    companionExpand: document.getElementById("companion-expand-btn"),
    settingsPanel: document.getElementById("settings-panel"),
    settingsBackdrop: document.getElementById("settings-backdrop"),
    settingsClose: document.getElementById("settings-close"),
    mascotSlot: document.getElementById("mascot-slot"),
    alwaysListen: document.getElementById("always-listen"),
    alwaysListenMain: document.getElementById("always-listen-main"),
    alwaysHint: document.getElementById("always-listen-hint"),
    alwaysLocale: document.getElementById("always-locale"),
    alwaysOnDevice: document.getElementById("always-on-device"),
    enginePill: document.getElementById("engine-pill"),
    alwaysEngineApple: document.getElementById("always-engine-apple"),
    alwaysEngineWhisper: document.getElementById("always-engine-whisper"),
    statusAlways: document.getElementById("status-always"),
    dAlways: document.getElementById("d-always"),
    detailsToggle: document.getElementById("details-toggle"),
    detailsBody: document.getElementById("details-body"),
    modeDictation: document.getElementById("mode-dictation"),
    modeWhisper: document.getElementById("mode-whisper"),
    whisperDeps: document.getElementById("whisper-deps"),
    composerTools: document.getElementById("composer-tools"),
    micBtn: document.getElementById("mic-btn"),
    levelFill: document.getElementById("level-fill"),
    hintText: document.getElementById("hint-text"),
    contextEnabled: document.getElementById("context-enabled"),
    contextEnabledLabel: document.getElementById("context-enabled-label"),
    contextPrivacyHint: document.getElementById("context-privacy-hint"),
    generativeModel: document.getElementById("generative-model"),
    generativeModelLabel: document.getElementById("generative-model-label"),
    generativeModelHint: document.getElementById("generative-model-hint"),
    contextRetention: document.getElementById("context-retention"),
    contextRetentionLabel: document.getElementById("context-retention-label"),
    contextClearBtn: document.getElementById("context-clear-btn"),
    contextClearStatus: document.getElementById("context-clear-status"),
    ttsEnabled: document.getElementById("tts-enabled"),
    ttsEnabledLabel: document.getElementById("tts-enabled-label"),
    ttsHint: document.getElementById("tts-hint"),
    vemaEnabled: document.getElementById("vema-enabled"),
    vemaEnabledLabel: document.getElementById("vema-enabled-label"),
    vemaPrivacyHint: document.getElementById("vema-privacy-hint"),
    vemaDryRun: document.getElementById("vema-dry-run"),
    vemaDryRunLabel: document.getElementById("vema-dry-run-label"),
    vemaOllamaModel: document.getElementById("vema-ollama-model"),
    vemaModelLabel: document.getElementById("vema-model-label"),
    vemaModelHint: document.getElementById("vema-model-hint"),
    vemaTransportLabel: document.getElementById("vema-transport-label"),
    vemaTransportValue: document.getElementById("vema-transport-value"),
    dOllaya: document.getElementById("d-ollaya"),
    dChatModel: document.getElementById("d-chat-model"),
    dModel: document.getElementById("d-model"),
    dSpeech: document.getElementById("d-speech"),
    dWorker: document.getElementById("d-worker"),
    dScore: document.getElementById("d-score"),
    dDecide: document.getElementById("d-decide"),
    dTool: document.getElementById("d-tool"),
    dThreshold: document.getElementById("d-threshold"),
    dRaw: document.getElementById("d-raw"),
  };

  const CONTEXT_COPY = {
    en: {
      enabledLabel: "Keep short-lived speech context",
      generativeModelLabel: "Chat model",
      retentionLabel: "Retention",
      clearBtn: "Clear context now",
      cleared: "Context cleared",
      offClears: "Context off — buffer cleared",
    },
    es: {
      enabledLabel: "Conservar contexto breve del habla",
      generativeModelLabel: "Modelo de chat (Ollama)",
      retentionLabel: "Retención",
      clearBtn: "Borrar contexto ahora",
      cleared: "Contexto borrado",
      offClears: "Contexto desactivado — búfer vaciado",
    },
  };

  const VEMA_COPY = {
    en: {
      enabledLabel: "Allow Maestro task handoff",
      dryRunLabel: "Dry-run (validate only)",
      modelLabel: "Sanitize model (Ollama)",
      transportLabel: "Transport",
      modelPlaceholder: "(empty = context model)",
    },
    es: {
      enabledLabel: "Permitir enviar tareas a Maestro",
      dryRunLabel: "Simulación (solo validar)",
      modelLabel: "Modelo de sanitizado (Ollama)",
      transportLabel: "Transporte",
      modelPlaceholder: "(vacío = modelo de contexto)",
    },
  };

  let busy = false;
  let speechBusy = false;
  let mqOutcomeSeq = 0;
  let mqPollTimer = null;
  let enqueueInFlight = false;
  let mqBusy = false;
  /** Authoritative active MQ request id from Python snapshot. */
  let activeMqRequestId = null;
  /** S/N in flight: disable repeats until next active is established. */
  let snInFlight = false;
  let snPendingTargetId = null;
  let lastQueueHasWork = false;
  let submitTimer = null;
  let lastEditAt = 0;
  let detailsOpen = false;
  let settingsOpen = false;
  let speechMode = MODE_DICTATION;
  let speechPhase = "idle";
  let pollTimer = null;
  /** Monotonic token so stale async outcomes cannot overwrite a newer reply. */
  let responseGeneration = 0;
  let lastAppliedGeneration = 0;
  /** Apply each Always Listening outcome once (poll otherwise re-clears the input). */
  let lastAlwaysResultSeq = 0;
  /** True after the user edits the command box; AL must not overwrite it. */
  let manualCommandDirty = false;
  let lastAutoCommand = "";
  let lastAutoAt = 0;
  /** Poll orchestration phase while submit() is in flight (no evaluate_js). */
  let responseProgressTimer = null;

  /** Header mascot controller (procedural canvas; optional). */
  let mascot = null;
  let mascotOrchPhase = null;
  let mascotResponsePhase = null;
  let mascotResponseSource = null;
  let mascotOutcomeState = null;
  let mascotExecuted = false;
  let mascotSpeakingLive = false;
  let mascotTtsSynthesizing = false;
  let ttsPlaybackTimer = null;
  let mascotAlways = {
    enabled: false,
    phase: "disabled",
    wake_armed: false,
    extended_capturing: false,
  };

  function syncMascot(extra) {
    if (!mascot) return;
    const payload = {
      busy,
      execute_mode: !!(els.execute && els.execute.checked),
      speech_phase: speechPhase,
      always_enabled: !!mascotAlways.enabled,
      always_phase: mascotAlways.phase || "disabled",
      wake_armed: !!mascotAlways.wake_armed,
      extended_capturing: !!mascotAlways.extended_capturing,
      orch_phase: mascotOrchPhase,
      response_phase: mascotResponsePhase,
      response_source: mascotResponseSource,
      outcome_state: mascotOutcomeState,
      executed: !!mascotExecuted,
      speaking_playback: !!mascotSpeakingLive,
      tts_synthesizing: !!mascotTtsSynthesizing,
      muted: false,
      ...(extra || {}),
    };
    mascot.update(payload);
  }

  function labelForIntent(intent) {
    if (!intent) return "—";
    return INTENT_LABELS[intent] || intent.replaceAll("_", " ");
  }


  let vemaSelectedOrdinal = null;

  function renderVemaConfirmation(outcome) {
    if (!els.vemaConfirmBar) return;
    const pending = !!(outcome && outcome.vema_pending);
    const cands = (outcome && outcome.vema_candidates) || [];
    if (!pending || !cands.length) {
      els.vemaConfirmBar.hidden = true;
      if (els.vemaCandidates) els.vemaCandidates.innerHTML = "";
      vemaSelectedOrdinal = null;
      return;
    }
    els.vemaConfirmBar.hidden = false;
    if (!els.vemaCandidates) return;
    els.vemaCandidates.innerHTML = "";
    cands.forEach((c) => {
      const row = document.createElement("div");
      row.className = "vema-cand";
      row.setAttribute("role", "listitem");
      const idx = c.index || 0;
      const selected = !!c.selected || vemaSelectedOrdinal === idx;
      row.dataset.selected = selected ? "true" : "false";
      row.innerHTML =
        `<span class="vema-cand-idx">${idx}</span>` +
        `<span><div>${escapeHtml(c.title || "(untitled)")}</div>` +
        `<div class="vema-cand-meta">${escapeHtml(
          [c.project_id, c.host, c.ref ? String(c.ref).slice(0, 12) : ""]
            .filter(Boolean)
            .join(" · ")
        )}</div></span>`;
      row.addEventListener("click", () => {
        vemaSelectedOrdinal = idx;
        if (apiReady() && window.pywebview.api.vema_select_candidate) {
          window.pywebview.api.vema_select_candidate(idx).then((res) => {
            renderVemaConfirmation(res || { vema_pending: true, vema_candidates: cands.map((x) => ({
              ...x,
              selected: x.index === idx,
            }))});
            if (res && (res.response_text || res.result_text)) {
              setResponseFromOutcome(res);
            }
          }).catch(() => {});
        } else {
          renderVemaConfirmation({
            vema_pending: true,
            vema_candidates: cands.map((x) => ({ ...x, selected: x.index === idx })),
          });
        }
      });
      els.vemaCandidates.appendChild(row);
    });
  }

  function escapeHtml(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }


  function setResponseFromOutcome(outcome) {
    try {
      if (typeof applyOutcomeToResponsePanel === "function") {
        applyOutcomeToResponsePanel(outcome);
        return;
      }
    } catch (e) {}
    if (els.responseBody) {
      els.responseBody.textContent =
        (outcome && (outcome.response_text || outcome.result_text)) || "";
    }
    renderVemaConfirmation(outcome || {});
  }

  function apiReady() {
    return !!(window.pywebview && window.pywebview.api);
  }

  function setBusy(next) {
    busy = next;
    document.body.classList.toggle("is-busy", busy);
    syncControls();
    syncMascot();
  }

  function syncControls() {
    const recording = speechPhase === "recording";
    const whisperBusy =
      speechPhase === "loading_whisper" || speechPhase === "transcribing";
    // RUN stays available while processing/speaking so requests can enqueue.
    els.runBtn.disabled = recording || enqueueInFlight;
    els.command.disabled = recording;
    els.execute.disabled = false;
    const canStopNext =
      busy || speechBusy || mqBusy || recording || whisperBusy || snInFlight;
    const sync = window.VegaMqGuiSync;
    const sn = sync && sync.snControlState
      ? sync.snControlState(snInFlight, canStopNext)
      : {
          disabled: snInFlight || !canStopNext,
          hidden: snInFlight ? false : !canStopNext,
          label: snInFlight ? "Stopping..." : "S/N",
        };
    els.cancelBtn.disabled = sn.disabled;
    els.cancelBtn.hidden = sn.hidden;
    els.cancelBtn.textContent = sn.label;
    els.micBtn.disabled =
      busy || whisperBusy || speechMode !== MODE_WHISPER;
    if (els.modeDictation) els.modeDictation.disabled = recording || whisperBusy;
    if (els.modeWhisper) els.modeWhisper.disabled = recording || whisperBusy;
  }

  function setStatus(state, label) {
    const key = String(state || "ready").toLowerCase();
    els.statusDot.dataset.state = key;
    els.statusLabel.textContent = label || state || "Ready";
    if (key === "speaking") document.body.dataset.wave = "speaking";
    else if (key === "listening" || key === "recording") document.body.dataset.wave = "listening";
    else document.body.dataset.wave = "idle";
    paintWaveform(key);
  }

  function paintStartup(st) {
    const overlay = document.getElementById("init-overlay");
    const engines = (st && st.engines) || {};
    const map = { laya: "laya", qwen: "qwen35", qwen3_tts: "qwen3_tts", reference_b: "reference_b", speech: "speech" };
    let done = 0;
    let total = 0;
    Object.keys(map).forEach((view) => {
      const eng = engines[map[view]] || engines[view] || {};
      const status = String(eng.status || "pending");
      const row = document.querySelector('#init-list li[data-engine="' + view + '"]');
      if (row) {
        row.dataset.status = status;
        const state = row.querySelector(".init-state");
        if (state) state.textContent = status;
      }
      total += 1;
      if (status === "ready" || status === "skipped") done += 1;
      const detailId = { laya: "d-ready-laya", qwen: "d-ready-qwen", qwen3_tts: "d-ready-tts", reference_b: "d-ready-refb", speech: "d-ready-speech" }[view];
      const detail = document.getElementById(detailId);
      if (detail) detail.textContent = status + (eng.detail ? " · " + eng.detail : "");
    });
    const fill = document.getElementById("init-progress-fill");
    if (fill) fill.style.width = Math.max(8, Math.round((done / Math.max(1, total)) * 100)) + "%";
    const phase = String((st && st.phase) || "pending").toLowerCase();
    const kicker = document.getElementById("init-kicker");
    const retry = document.getElementById("init-retry");
    if (phase === "ready") {
      if (kicker) kicker.textContent = "All systems online.";
      if (overlay) overlay.hidden = true;
      document.body.dataset.startup = "ready";
      if (retry) retry.hidden = true;
    } else if (phase === "failed") {
      if (kicker) kicker.textContent = "Startup failed";
      if (overlay) overlay.hidden = false;
      document.body.dataset.startup = "failed";
      if (retry) retry.hidden = false;
    } else {
      if (kicker) kicker.textContent = "Initializing systems...";
      if (overlay) overlay.hidden = false;
      document.body.dataset.startup = "loading";
      if (retry) retry.hidden = true;
    }
  }

  window.__vegaModelStartupUI = function (st) {
    paintStartup(st);
    const phase = String((st && st.phase) || "pending").toLowerCase();
    if (phase === "ready") {
      if (document.body.dataset.modelStartup === "1") {
        delete document.body.dataset.modelStartup;
        setStatus("ready", "Ready");
        mascotOrchPhase = null;
        mascotResponsePhase = null;
        syncMascot();
      }
      return;
    }
    document.body.dataset.modelStartup = "1";
    if (phase === "failed") {
      const engines = (st && st.engines) || {};
      const failed = Object.keys(engines).filter((k) => (engines[k] || {}).status === "failed");
      const detail = failed.length ? failed.join(", ") : "required engine";
      setStatus("error", "Startup failed: " + detail);
      mascotOrchPhase = null;
      mascotResponsePhase = "failed";
    } else {
      setStatus("processing", "Initializing systems...");
      mascotOrchPhase = "thinking";
      mascotResponsePhase = "processing";
    }
    syncMascot();
  };


  function toneForState(state) {
    const sync = window.VegaMqGuiSync;
    if (sync && sync.toneForSemantic) {
      const mapped = sync.toneForSemantic(state);
      if (mapped) return mapped;
    }
    switch (String(state || "").toLowerCase()) {
      case "completed":
      case "success":
      case "ready":
        return "ok";
      case "preview":
      case "recording":
        return "preview";
      case "rejected":
        return "warn";
      case "loading_whisper":
      case "transcribing":
      case "generating":
      case "thinking":
      case "retrieving":
      case "finalizing":
      case "processing":
      case "speaking":
      case "synthesizing":
      case "active":
        return "active";
      case "cancelled":
      case "canceled":
      case "cancelling":
      case "cancel":
        return "cancel";
      case "error":
      case "failed":
      case "timeout":
        return "err";
      default:
        return "";
    }
  }

  function beginResponseGeneration() {
    responseGeneration += 1;
    stopResponseProgressPoll();
    return responseGeneration;
  }

  function stopResponseProgressPoll() {
    if (responseProgressTimer != null) {
      clearInterval(responseProgressTimer);
      responseProgressTimer = null;
    }
  }

  function stopTtsPlaybackPoll() {
    if (ttsPlaybackTimer != null) {
      clearInterval(ttsPlaybackTimer);
      ttsPlaybackTimer = null;
    }
  }

  function applyTtsPlayback(snap) {
    if (!snap) return;
    const next = !!snap.speaking_playback;
    const nextSynth = !!snap.synthesizing;
    const queued = Number(snap.queued || 0);
    const phase = String(snap.phase || "idle").toLowerCase();
    // Pipeline active only for real speech work — not ListeningGate turn_open.
    const pipelineActive = !!(
      next ||
      nextSynth ||
      queued > 0 ||
      phase === "speaking" ||
      phase === "synthesizing" ||
      phase === "queued"
    );
    let changed = false;
    if (next !== mascotSpeakingLive) {
      mascotSpeakingLive = next;
      changed = true;
    }
    if (nextSynth !== mascotTtsSynthesizing) {
      mascotTtsSynthesizing = nextSynth;
      changed = true;
    }
    if (!pipelineActive) {
      // Force-clear sticky Processing/Synthesizing after drain.
      if (mascotSpeakingLive || mascotTtsSynthesizing) {
        mascotSpeakingLive = false;
        mascotTtsSynthesizing = false;
        changed = true;
      }
    }
    if (changed) {
      syncMascot();
    } else if (next || nextSynth) {
      // Keep Speaking fresher while amplitude is procedural.
      syncMascot();
    }
    // Keep header status aligned with the active turn audio lifecycle.
    if (pipelineActive && (lastQueueHasWork || activeMqRequestId)) {
      if (next) setStatus("speaking", "Speaking");
      else if (nextSynth) setStatus("processing", "Processing");
    }
    // Do not stop the poll at the first playback gap while synth/queue remains
    // (that froze SYNTHESIZING after LLM busy cleared).
    if (!pipelineActive && !busy && !lastQueueHasWork) {
      stopTtsPlaybackPoll();
    }
  }

  function startTtsPlaybackPoll() {
    if (ttsPlaybackTimer != null) return;
    if (!apiReady() || !window.pywebview.api.get_tts_playback) return;
    ttsPlaybackTimer = setInterval(async () => {
      if (!apiReady() || !window.pywebview.api.get_tts_playback) return;
      try {
        const snap = await window.pywebview.api.get_tts_playback();
        applyTtsPlayback(snap);
      } catch (_) {
        /* ignore */
      }
    }, 120);
  }


  function startResponseProgressPoll(generation) {
    stopResponseProgressPoll();
    responseProgressTimer = setInterval(async () => {
      if (generation !== responseGeneration || !apiReady()) return;
      try {
        const snap = await window.pywebview.api.get_response_progress();
        if (generation !== responseGeneration) return;
        if (!snap || !snap.active || !snap.phase) return;
        const phase = String(snap.phase).toLowerCase();
        if (!RESPONSE_IN_PROGRESS.has(phase)) return;
        mascotOrchPhase = phase;
        mascotResponsePhase = phase;
        startTtsPlaybackPoll();
        syncMascot();
        const live =
          (snap.streamed_text && String(snap.streamed_text)) ||
          (snap.text && String(snap.text)) ||
          "";
        setResponsePanel(
          phase,
          live || RESPONSE_PHASE_PLACEHOLDERS[phase] || "",
          snap.source_label || "Qwen",
          generation
        );
      } catch (_) {
        /* ignore poll errors while submit is in flight */
      }
    }, 200);
  }

  function setResponsePanel(phase, text, sourceLabel, generation) {
    if (generation != null && generation !== responseGeneration) {
      return false;
    }
    if (generation != null) {
      lastAppliedGeneration = generation;
    }
    const key = String(phase || "idle").toLowerCase();
    if (els.responsePanel) els.responsePanel.dataset.phase = key;
    if (els.responseBadge) {
      els.responseBadge.textContent = RESPONSE_PHASE_LABELS[key] || key;
      els.responseBadge.dataset.tone = toneForState(key);
    }
    if (els.responseSource) {
      const label = (sourceLabel || "").trim();
      els.responseSource.hidden = !label;
      els.responseSource.textContent = label;
    }
    if (els.responseBody) {
      let body;
      if (RESPONSE_IN_PROGRESS.has(key)) {
        // Show streamed assistant text when available; otherwise placeholders.
        const live = (text && String(text).trim()) || "";
        const looksLikePlaceholder = !live || live.endsWith("…") || live.endsWith("...");
        if (live && (key === "streaming" || key === "acknowledging" || key === "tool" || !looksLikePlaceholder)) {
          body = live;
        } else {
          body =
            RESPONSE_PHASE_PLACEHOLDERS[key] ||
            live ||
            "Thinking…";
        }
      } else if (text && String(text).length) {
        body = String(text);
      } else if (key === "idle") {
        body = "How can I help you?";
      } else {
        body = "—";
      }
      els.responseBody.textContent = body;
    }
    mascotResponsePhase = key === "idle" ? null : key;
    if (sourceLabel) {
      const sl = String(sourceLabel).toLowerCase();
      if (sl.includes("maestro")) mascotResponseSource = "maestro";
      else if (sl.includes("qwen")) mascotResponseSource = "qwen";
    }
    syncMascot();
    return true;
  }

  function applyResponseFromOutcome(outcome, generation) {
    if (generation != null && generation !== responseGeneration) {
      return false;
    }
    const phase = String(outcome.response_phase || "idle").toLowerCase();
    const show = outcome.response_show_answer !== false && phase !== "idle";
    const text = show
      ? outcome.response_text || outcome.result_text || ""
      : "";
    const label = outcome.response_label || "";
    setResponsePanel(phase === "idle" ? "idle" : phase, text, label, generation);

    if (els.dLlm) {
      let model = "—";
      try {
        const raw = outcome.details_json ? JSON.parse(outcome.details_json) : null;
        if (raw && raw.generative_model) model = String(raw.generative_model);
        else if (outcome.response_source === "qwen" || outcome.response_source === "maestro") {
          model = outcome.response_label || outcome.response_source;
        }
        if (els.dLlmMs) {
          els.dLlmMs.textContent =
            raw && raw.generative_ms != null
              ? `${Number(raw.generative_ms).toFixed(1)} ms`
              : outcome.response_source === "qwen" || outcome.response_source === "maestro"
                ? outcome.tool_ms == null || Number(outcome.tool_ms) === 0
                  ? "—"
                  : `${Number(outcome.tool_ms).toFixed(1)} ms`
                : "—";
        }
      } catch (_) {
        if (els.dLlmMs) els.dLlmMs.textContent = "—";
      }
      els.dLlm.textContent = model;
    }
    return true;
  }

  function applySpeechMode(mode, deps) {
    speechMode = mode === MODE_WHISPER ? MODE_WHISPER : MODE_DICTATION;
    document.body.dataset.speechMode = speechMode;
    els.modeDictation.checked = speechMode === MODE_DICTATION;
    els.modeWhisper.checked = speechMode === MODE_WHISPER;
    els.composerTools.hidden = speechMode !== MODE_WHISPER;
    els.modePill.textContent = speechMode === MODE_WHISPER ? "Whisper" : "Dictation";
    els.hintText.textContent =
      speechMode === MODE_WHISPER ? "MLX Whisper · mic to record" : "macOS Dictation";
    els.dSpeech.textContent = speechMode;
    if (deps) updateWhisperDeps(deps);
    syncControls();
  }

  function updateWhisperDeps(deps) {
    if (!deps) return;
    if (deps.ready) {
      els.whisperDeps.textContent = "Whisper packages installed. Model loads only when you record.";
      els.whisperDeps.dataset.state = "ready";
    } else {
      const missing = [];
      if (!deps.sounddevice) missing.push("sounddevice");
      if (!deps.mlx_whisper) missing.push("mlx-whisper");
      els.whisperDeps.textContent = `Optional install needed (${missing.join(", ")}). Run ./install-whisper.sh`;
      els.whisperDeps.dataset.state = "missing";
    }
  }

  function applySpeechPhase(snap) {
    speechPhase = snap.phase || "idle";
    document.body.dataset.speechPhase = speechPhase;
    speechBusy =
      speechPhase === "recording" ||
      speechPhase === "loading_whisper" ||
      speechPhase === "transcribing";

    const labels = {
      idle: "Ready",
      recording: "Recording",
      loading_whisper: "Loading Whisper",
      transcribing: "Transcribing",
      ready: "Ready",
      error: "Error",
    };
    if (!busy) {
      if (speechPhase === "idle" || speechPhase === "ready") {
        setStatus(speechPhase === "error" ? "error" : "ready", labels[speechPhase] || "Ready");
      } else {
        setStatus(speechPhase, labels[speechPhase] || speechPhase);
      }
    }

    if (typeof snap.level === "number") {
      const pct = Math.min(100, Math.round(snap.level * 140));
      els.levelFill.style.width = `${pct}%`;
    }

    els.dWorker.textContent = snap.worker_pid ? `pid ${snap.worker_pid}` : "none";
    if (snap.message && (speechPhase === "error" || speechPhase === "ready")) {
      els.resultDetail.textContent = snap.message;
    }
    if (snap.whisper_deps) updateWhisperDeps(snap.whisper_deps);
    syncControls();
    syncMascot();
  }

  function applyOutcome(outcome, generation) {
    const token = generation == null ? responseGeneration : generation;
    if (token !== responseGeneration) {
      return;
    }
    const outcomeMqId =
      outcome.mq_request_id != null
        ? String(outcome.mq_request_id)
        : outcome.request_id != null
          ? String(outcome.request_id)
          : null;
    const sync = window.VegaMqGuiSync;
    const speakingOrSynth = !!(mascotSpeakingLive || mascotTtsSynthesizing);
    const allow = sync
      ? sync.shouldApplyMqOutcome(activeMqRequestId, outcomeMqId, lastQueueHasWork)
      : !(activeMqRequestId && outcomeMqId && outcomeMqId !== activeMqRequestId);
    if (!allow) {
      // Stale callback from a previous MQ turn — ignore.
      return;
    }
    if (outcomeMqId) {
      activeMqRequestId = outcomeMqId;
    }
    const state = outcome.state || "Error";
    const statusInfo = sync
      ? sync.statusAfterOutcome(state, lastQueueHasWork, speakingOrSynth)
      : {
          key:
            lastQueueHasWork || speakingOrSynth
              ? speakingOrSynth
                ? "speaking"
                : "processing"
              : state === "Error" || state === "Cancelled"
                ? String(state).toLowerCase()
                : "ready",
          label:
            lastQueueHasWork || speakingOrSynth
              ? speakingOrSynth
                ? "Speaking"
                : "Processing"
              : state === "Error" || state === "Cancelled"
                ? state
                : "Ready",
        };
    const stEarly = String(state || "").toLowerCase();
    const cancelYields =
      (stEarly === "cancelled" || stEarly === "canceled") &&
      (lastQueueHasWork || speakingOrSynth);
    const badge = state === "Completed" ? "Success" : state;
    const badgeMap = { Idle: "Idle", Success: "Success", Completed: "Success", Preview: "Preview", Rejected: "Rejected", Error: "Error", Cancelled: "Cancelled" };
    if (cancelYields) {
      els.resultBadge.textContent = speakingOrSynth ? "Speaking" : "Processing";
      els.resultBadge.dataset.tone = "active";
    } else {
      els.resultBadge.textContent = badgeMap[badge] || badge;
      els.resultBadge.dataset.tone = toneForState(state);
    }
    setStatus(statusInfo.key, statusInfo.label);

    const intentLabel = labelForIntent(outcome.intent);
    if (state === "Rejected" && !outcome.intent) {
      els.resultAction.textContent = "No action";
    } else if (outcome.intent) {
      els.resultAction.textContent = intentLabel;
    } else if (cancelYields) {
      els.resultAction.textContent = speakingOrSynth ? "Speaking" : "Deciding…";
    } else if (state === "Cancelled") {
      els.resultAction.textContent = "Cancelled";
    } else {
      els.resultAction.textContent = "—";
    }

    els.resultDetail.textContent = outcome.result_text || "—";

    if (outcome.transcript) {
      els.resultCommand.hidden = false;
      els.resultCommand.textContent = `“${outcome.transcript}”`;
    } else {
      els.resultCommand.hidden = true;
      els.resultCommand.textContent = "";
    }

    const score =
      outcome.model_score == null ? "—" : Number(outcome.model_score).toFixed(4);
    els.dScore.textContent = score;
    els.dDecide.textContent =
      outcome.decide_ms == null ? "—" : `${Number(outcome.decide_ms).toFixed(1)} ms`;
    els.dTool.textContent =
      outcome.tool_ms == null || Number(outcome.tool_ms) === 0
        ? "—"
        : `${Number(outcome.tool_ms).toFixed(1)} ms`;
    els.dRaw.textContent = outcome.details_json || "—";

    const stLower = String(state || "").toLowerCase();
    const isCancel = stLower === "cancelled" || stLower === "canceled";
    const presentCancel = sync
      ? sync.shouldPresentCancellation(
          activeMqRequestId,
          outcomeMqId,
          lastQueueHasWork
        )
      : !(activeMqRequestId && outcomeMqId && outcomeMqId !== activeMqRequestId);

    if (isCancel) {
      // Never treat intentional cancel as Failed (MQ may still send response_phase=failed).
      if (presentCancel && !lastQueueHasWork && !speakingOrSynth) {
        setResponsePanel("cancelled", "Cancelled", "", token);
      } else if (!presentCancel || lastQueueHasWork || speakingOrSynth) {
        // Next turn owns RESPONSE; skip sticking Cancelled / Failed.
      } else {
        setResponsePanel("cancelled", "Cancelled", "", token);
      }
    } else {
      applyResponseFromOutcome(outcome, token);
    }

    // Success / cancel / error are transient flashes only — do not stick outcome_state.
    mascotOutcomeState = null;
    mascotExecuted = false;
    mascotResponseSource = outcome.response_source || mascotResponseSource;
    mascotOrchPhase = null;
    if (!isCancel || (!lastQueueHasWork && !speakingOrSynth && presentCancel)) {
      const respPhase = String(outcome.response_phase || "").toLowerCase();
      if (isCancel) {
        mascotResponsePhase = "cancelled";
      } else {
        mascotResponsePhase = respPhase && respPhase !== "idle" ? respPhase : null;
      }
    }
    syncMascot();
    if (mascot) {
      if (isCancel) {
        mascot.flash("cancel", 600);
      } else if (stLower === "error" || stLower === "failed") {
        mascot.flash("error", 800);
      } else if (stLower === "completed" && outcome.executed) {
        mascot.flash("success", 700);
      }
    }

    // Typed Run clears the box. Always Listening must keep live partials visible.
    if (
      ["Preview", "Completed", "Rejected"].includes(state) &&
      !outcome.from_always_listen
    ) {
      els.command.value = "";
      manualCommandDirty = false;
    }
  }

  function focusCommand() {
    requestAnimationFrame(() => {
      els.command.focus();
      const len = els.command.value.length;
      els.command.setSelectionRange(len, len);
    });
  }

  function scheduleSubmit() {
    if (submitTimer != null) clearTimeout(submitTimer);
    submitTimer = setTimeout(submitSettled, DICTATION_SETTLE_MS);
  }

  async function submitSettled() {
    submitTimer = null;
    const age = performance.now() - lastEditAt;
    if (age < DICTATION_SETTLE_MS) {
      scheduleSubmit();
      return;
    }
    await runNow();
  }



  function queueHasWorkFromSnap(snap) {
    if (!snap) return false;
    return !!(snap.has_work || snap.busy || snap.active || (snap.pending_count > 0));
  }

  function presentActiveMqTurn(requestId, preview) {
    // New dispatch: clear previous turn presentation and bind to this request.
    activeMqRequestId = requestId ? String(requestId) : null;
    if (!activeMqRequestId) return;
    const gen = beginResponseGeneration();
    setBusy(true);
    setStatus("processing", "Processing");
    els.resultBadge.textContent = "Processing";
    els.resultBadge.dataset.tone = "active";
    els.resultAction.textContent = "Deciding…";
    els.resultDetail.textContent = preview
      ? `Active: ${preview}`
      : "Asking Ollaya";
    setResponsePanel("thinking", "Thinking…", "", gen);
    startResponseProgressPoll(gen);
    startTtsPlaybackPoll();
    mascotOrchPhase = "thinking";
    mascotResponsePhase = "processing";
    mascotOutcomeState = null;
    syncMascot();
  }

  function applyQueueSnapshot(snap) {
    if (!els.queuePanel) return;
    const pending = (snap && snap.pending) || [];
    const active = snap && snap.active;
    const count = Number((snap && snap.pending_count) || pending.length || 0);
    const hasWork = !!(snap && (snap.has_work || snap.busy || active || count > 0));
    mqBusy = !!(snap && snap.busy) || !!active || count > 0;
    // Authoritative Python snapshot only. Keep panel visible while work remains.
    els.queuePanel.hidden = !hasWork;
    if (els.queueCount) {
      els.queueCount.textContent =
        count === 1 ? "1 pending" : `${count} pending`;
    }
    if (els.queueActive) {
      if (active) {
        els.queueActive.hidden = false;
        els.queueActive.textContent = `Running: ${active.preview || active.text || ""}`;
        els.queueActive.dataset.requestId = active.request_id || "";
      } else {
        els.queueActive.hidden = true;
        els.queueActive.textContent = "";
        delete els.queueActive.dataset.requestId;
      }
    }
    if (els.queueList) {
      const existing = new Map();
      Array.from(els.queueList.children).forEach((li) => {
        const id = li.dataset.requestId;
        if (id) existing.set(id, li);
      });
      const keep = new Set(pending.map((item) => item.request_id));
      existing.forEach((li, id) => {
        if (!keep.has(id)) li.remove();
      });
      pending.forEach((item) => {
        let li = existing.get(item.request_id);
        if (!li) {
          li = document.createElement("li");
          li.dataset.requestId = item.request_id;
          const span = document.createElement("span");
          span.className = "q-text";
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "q-remove";
          btn.textContent = "Remove";
          btn.title = "Remove pending request";
          btn.addEventListener("click", () => removePending(item.request_id));
          li.appendChild(span);
          li.appendChild(btn);
          els.queueList.appendChild(li);
        }
        const span = li.querySelector(".q-text");
        if (span) span.textContent = item.preview || item.text || item.request_id;
      });
    }
    lastQueueHasWork = hasWork;
    const nextActiveId = active && active.request_id ? String(active.request_id) : null;
    const sync = window.VegaMqGuiSync;
    const transition = sync
      ? sync.activeTurnTransition(activeMqRequestId, nextActiveId)
      : {
          changed: nextActiveId !== activeMqRequestId,
          activeId: nextActiveId,
        };
    if (transition.changed) {
      if (transition.activeId) {
        presentActiveMqTurn(
          transition.activeId,
          active && (active.preview || active.text)
        );
      } else {
        activeMqRequestId = null;
      }
    }
    if (mqBusy || hasWork) setBusy(true);
    else if (!speechBusy && !mascotSpeakingLive && !mascotTtsSynthesizing) {
      setBusy(false);
    }
    maybeClearSnPending(nextActiveId);
    syncControls();
  }

  function maybeClearSnPending(nextActiveId) {
    const sync = window.VegaMqGuiSync;
    const clear = sync && sync.shouldClearSnPending
      ? sync.shouldClearSnPending(snInFlight, snPendingTargetId, nextActiveId)
      : snInFlight &&
        (snPendingTargetId == null ||
          String(snPendingTargetId) !== String(nextActiveId || ""));
    if (!clear) return;
    snInFlight = false;
    snPendingTargetId = null;
  }

  async function removePending(requestId) {
    if (!apiReady() || !window.pywebview.api.cancel_pending_request) return;
    try {
      const res = await window.pywebview.api.cancel_pending_request(requestId);
      applyQueueSnapshot(res && res.snapshot);
    } catch (_) {
      /* ignore */
    }
  }

  function stopMqPoll() {
    if (mqPollTimer != null) {
      clearInterval(mqPollTimer);
      mqPollTimer = null;
    }
  }

  function startMqPoll() {
    stopMqPoll();
    mqPollTimer = setInterval(async () => {
      if (!apiReady() || !window.pywebview.api.get_message_queue) return;
      try {
        const snap = await window.pywebview.api.get_message_queue();
        applyQueueSnapshot(snap);
        if (window.pywebview.api.get_mq_outcome) {
          const pack = await window.pywebview.api.get_mq_outcome(mqOutcomeSeq);
          if (pack && pack.has_outcome && pack.outcome) {
            mqOutcomeSeq = Number(pack.seq || mqOutcomeSeq);
            const outcome = pack.outcome;
            const outcomeMqId =
              outcome.mq_request_id != null
                ? String(outcome.mq_request_id)
                : null;
            const hasWork = queueHasWorkFromSnap(snap);
            lastQueueHasWork = hasWork;
            const sync = window.VegaMqGuiSync;
            const allow = sync
              ? sync.shouldApplyMqOutcome(
                  activeMqRequestId,
                  outcomeMqId,
                  hasWork
                )
              : true;
            if (allow) {
              // Keep current generation if this outcome matches the active turn
              // already presented; otherwise open a fresh generation.
              let gen = responseGeneration;
              if (
                !outcomeMqId ||
                !activeMqRequestId ||
                outcomeMqId !== activeMqRequestId
              ) {
                gen = beginResponseGeneration();
              }
              lastAppliedGeneration = gen;
              applyOutcome(outcome, gen);
              startTtsPlaybackPoll();
            }
            if (
              !hasWork &&
              !speechBusy &&
              !mascotSpeakingLive &&
              !mascotTtsSynthesizing
            ) {
              setBusy(false);
            }
          }
        }
        if (!(snap.has_work || snap.busy || (snap.pending_count > 0)) && !speechBusy) {
          stopMqPoll();
        }
      } catch (_) {
        /* ignore */
      }
    }, 200);
  }

  async function runNow() {
    if (enqueueInFlight) return;
    const text = els.command.value.trim();
    if (
      text &&
      text === lastAutoCommand &&
      Date.now() - lastAutoAt < 4000
    ) {
      // Same utterance already auto-dispatched - do not double-run.
      return;
    }
    if (!text) {
      setStatus("rejected", "Rejected");
      els.resultBadge.textContent = "Rejected";
      els.resultBadge.dataset.tone = "warn";
      els.resultAction.textContent = "No action";
      els.resultDetail.textContent = "Empty input";
      els.resultCommand.hidden = true;
      focusCommand();
      return;
    }
    if (!apiReady()) {
      setStatus("error", "Error");
      els.resultDetail.textContent = "UI bridge not ready";
      return;
    }

    enqueueInFlight = true;
    syncControls();
    startMqPoll();
    startTtsPlaybackPoll();

    try {
      const outcome = await window.pywebview.api.submit(text, !!els.execute.checked);
      if (!outcome || outcome.ok === false || outcome.queued === false) {
        setStatus("rejected", "Rejected");
        els.resultBadge.textContent = "Rejected";
        els.resultBadge.dataset.tone = "warn";
        els.resultAction.textContent = "Queue";
        els.resultDetail.textContent =
          (outcome && (outcome.result_text || outcome.response_text)) ||
          "Could not queue request";
        applyQueueSnapshot(outcome && outcome.mq);
        return;
      }
      // Clear only after successful queue insertion.
      els.command.value = "";
      manualCommandDirty = false;
      applyQueueSnapshot(outcome.mq);
      if (outcome.started) {
        presentActiveMqTurn(
          outcome.request_id || (outcome.mq && outcome.mq.active && outcome.mq.active.request_id),
          text
        );
      } else {
        setStatus("queued", "Queued");
        els.resultBadge.textContent = "Queued";
        els.resultBadge.dataset.tone = "warn";
        els.resultAction.textContent = "Waiting";
        els.resultDetail.textContent = "Request queued behind the active turn";
      }
    } catch (err) {
      setStatus("error", "Error");
      els.resultBadge.textContent = "Error";
      els.resultBadge.dataset.tone = "err";
      els.resultAction.textContent = "Failed";
      els.resultDetail.textContent = String(err && err.message ? err.message : err);
    } finally {
      enqueueInFlight = false;
      syncControls();
      focusCommand();
    }
  }

  async function cancel() {
    if (!apiReady()) return;
    // Idempotent guard: ignore repeat clicks while S/N is pending for a target.
    if (snInFlight) return;
    const targetId = activeMqRequestId ? String(activeMqRequestId) : null;
    const clientClickMs = Date.now();
    snInFlight = true;
    snPendingTargetId = targetId;
    setStatus("cancelling", "Stopping...");
    els.resultBadge.textContent = "Stopping...";
    els.resultBadge.dataset.tone = "warn";
    els.resultAction.textContent = "S/N";
    els.resultDetail.textContent = targetId
      ? "Canceling " + targetId.slice(0, 12) + "..."
      : "Canceling active turn...";
    syncControls();
    try {
      if (window.console && console.info) {
        console.info("[vega] sn.click", {
          target_request_id: targetId,
          client_click_ms: clientClickMs,
        });
      }
    } catch (_) {
      /* ignore */
    }
    let result = null;
    try {
      if (window.pywebview.api.stop_next) {
        result = await window.pywebview.api.stop_next(targetId, clientClickMs);
      } else {
        result = await window.pywebview.api.cancel();
      }
    } catch (_) {
      /* ignore */
    }
    try {
      if (window.console && console.info) {
        console.info("[vega] sn.ack", {
          action: result && result.action,
          reason: result && result.reason,
          canceled_request_id: result && result.canceled_request_id,
          click_to_handler_ms: result && result.click_to_handler_ms,
          click_to_ack_ms: result && result.click_to_ack_ms,
          gui_ack_ms: result && result.gui_ack_ms,
        });
      }
    } catch (_) {
      /* ignore */
    }
    if (result && result.action === "stop_next") {
      // Amber intentional-cancel pulse; never red / Failed.
      if (mascot) mascot.flash("cancel", 600);
      const snap = result.snapshot;
      const nextActiveId =
        snap && snap.active && snap.active.request_id
          ? String(snap.active.request_id)
          : null;
      const nextOwnsUi =
        !!(nextActiveId && targetId && nextActiveId !== String(targetId)) ||
        !!(snap && (snap.pending_count > 0 || (snap.pending || []).length));
      if (!nextOwnsUi || !nextActiveId || nextActiveId === String(targetId || "")) {
        // Brief Cancelled acknowledgement when next active is not yet established.
        stopResponseProgressPoll();
        const gen = beginResponseGeneration();
        setStatus("cancelled", "Cancelled");
        setResponsePanel("cancelled", "Cancelled", "", gen);
        els.resultBadge.textContent = "Cancelled";
        els.resultBadge.dataset.tone = "cancel";
        els.resultAction.textContent = "S/N";
        els.resultDetail.textContent = "Cancelled - advancing queue if pending";
      }
      // If the snapshot already advanced, applyQueueSnapshot presents the next turn.
    } else if (result && result.action === "idempotent_noop") {
      els.resultDetail.textContent = "S/N ignored (target already inactive)";
    }
    // Do not force Ready/idle here: wait for authoritative MQ snapshot.
    if (result && result.snapshot) {
      applyQueueSnapshot(result.snapshot);
    } else {
      maybeClearSnPending(activeMqRequestId);
    }
    startMqPoll();
    syncControls();
    focusCommand();
  }

  function setSettingsPane(pane) {
    const name = String(pane || "general");
    document.querySelectorAll(".settings-tab").forEach((btn) => {
      const on = btn.getAttribute("data-pane") === name;
      btn.setAttribute("aria-selected", on ? "true" : "false");
    });
    document.querySelectorAll(".settings-pane").forEach((el) => {
      const id = el.id || "";
      const match = id === `settings-pane-${name}`;
      el.hidden = !match;
    });
  }

  let modelDraft = "";
  let modelCommitted = "";

  function renderModelPicker(info) {
    const list = document.getElementById("model-picker-list");
    const value = document.getElementById("model-picker-value");
    const status = document.getElementById("ollama-status-text");
    const dot = document.getElementById("ollama-dot");
    const current = document.getElementById("model-current-line");
    const options = Array.isArray(info && info.options) ? info.options : [];
    const selected = String((info && (info.selected || info.configured)) || "");
    const loaded = String((info && info.loaded) || "");
    if (!modelCommitted) modelCommitted = selected;
    if (!modelDraft) modelDraft = selected;
    if (dot) dot.dataset.ok = info && info.ollama_ok ? "true" : "false";
    if (status) {
      if (!info || !info.ollama_ok) status.textContent = "Connection failure";
      else if (!options.length) status.textContent = "No models installed";
      else status.textContent = "Connected";
    }
    if (value) value.textContent = modelDraft || "Select a model";
    if (current) {
      current.textContent =
        "Current model: " + (selected || "none") +
        (loaded ? " · Loaded: " + loaded : " · Loaded: none");
    }
    if (!list) return;
    list.innerHTML = "";
    if (!info || !info.ollama_ok) {
      const li = document.createElement("li");
      li.textContent = (info && info.ollama_detail) || "Ollama is not reachable";
      list.appendChild(li);
      return;
    }
    if (!options.length) {
      const li = document.createElement("li");
      li.textContent = "No local models found";
      list.appendChild(li);
      return;
    }
    const isLoaded = (name) =>
      loaded && (name === loaded || loaded.indexOf(name) === 0 || name.indexOf(loaded) === 0);
    const ordered = options.slice().sort((a, b) => {
      const rank = (name) => (isLoaded(name) ? 0 : name === selected ? 1 : name === modelDraft ? 2 : 3);
      return rank(a) - rank(b) || a.localeCompare(b);
    });
    ordered.forEach((name) => {
      const li = document.createElement("li");
      li.setAttribute("role", "option");
      li.dataset.model = name;
      li.setAttribute("aria-selected", name === modelDraft ? "true" : "false");
      const label = document.createElement("span");
      label.textContent = name;
      li.appendChild(label);
      const marks = document.createElement("span");
      marks.className = "model-marks";
      if (isLoaded(name)) {
        const tag = document.createElement("span");
        tag.className = "model-loaded";
        tag.textContent = "Loaded";
        marks.appendChild(tag);
      }
      if (name === modelDraft) {
        const tag = document.createElement("span");
        tag.className = "model-check";
        tag.textContent = "✓";
        marks.appendChild(tag);
      }
      if (marks.childElementCount) li.appendChild(marks);
      li.addEventListener("click", () => {
        modelDraft = name;
        if (els.generativeModel) els.generativeModel.value = name;
        renderModelPicker(info);
        list.hidden = true;
      });
      list.appendChild(li);
    });
  }

  async function refreshGenerativeModelSettings() {
    if (!apiReady() || !window.pywebview.api.get_generative_model_settings) return;
    try {
      const info = await window.pywebview.api.get_generative_model_settings();
      applyGenerativeModelSettings(info);
    } catch (e) {}
  }

  function fillModelSelect(selectEl, options, selected, emptyLabel) {
    if (!selectEl) return;
    const names = Array.isArray(options) ? options.slice() : [];
    const want = selected == null ? "" : String(selected);
    selectEl.innerHTML = "";
    if (emptyLabel != null) {
      const empty = document.createElement("option");
      empty.value = "";
      empty.textContent = emptyLabel;
      if (!want) empty.selected = true;
      selectEl.appendChild(empty);
    }
    names.forEach((name) => {
      const opt = document.createElement("option");
      opt.value = name;
      opt.textContent = name;
      if (name === want) opt.selected = true;
      selectEl.appendChild(opt);
    });
    if (want && !names.includes(want)) {
      const opt = document.createElement("option");
      opt.value = want;
      opt.textContent = want + " (saved)";
      opt.selected = true;
      selectEl.appendChild(opt);
    }
  }

  function applyGenerativeModelSettings(info) {
    if (!info) return;
    const options = Array.isArray(info.options) ? info.options : [];
    const selected = String(info.selected || "");
    modelCommitted = selected;
    if (!modelDraft) modelDraft = selected;
    fillModelSelect(els.generativeModel, options, modelDraft || selected, null);
    const vemaCurrent = els.vemaOllamaModel ? String(els.vemaOllamaModel.value || "") : "";
    fillModelSelect(
      els.vemaOllamaModel,
      options,
      vemaCurrent,
      "(empty = context model)"
    );
    renderModelPicker(info);
    if (selected) {
      if (els.dChatModel) els.dChatModel.textContent = selected;
      if (els.dLlm && (!els.dLlm.textContent || els.dLlm.textContent === "—")) {
        els.dLlm.textContent = selected;
      }
    }
    const loadedEl = document.getElementById("d-loaded-model");
    if (loadedEl) loadedEl.textContent = info.loaded || "none";
  }

  function setSettingsOpen(open) {
    settingsOpen = open;
    document.body.classList.toggle("settings-open", open);
    els.settingsPanel.hidden = !open;
    els.settingsBackdrop.hidden = !open;
    els.settingsBtn.setAttribute("aria-pressed", open ? "true" : "false");
    if (apiReady() && window.pywebview.api.set_chrome_title) {
      window.pywebview.api.set_chrome_title(open ? "Settings" : "VEGA").catch(() => {});
    }
    // Settings is an overlay — never resize the main window for it.
    if (open) setSettingsPane("general");
  }

  function setDetailsOpen(open) {
    detailsOpen = open;
    els.detailsBody.hidden = !open;
    els.detailsToggle.setAttribute("aria-expanded", open ? "true" : "false");
    if (open && settingsOpen) setSettingsOpen(false);
    if (apiReady() && window.pywebview.api.set_details_open) {
      window.pywebview.api.set_details_open(open).catch(() => {});
    }
  }

  function startPolling() {
    stopPolling();
    pollTimer = setInterval(async () => {
      if (!apiReady()) return;
      if (!(speechBusy || speechPhase === "recording")) {
        if (speechPhase === "idle" || speechPhase === "ready" || speechPhase === "error") {
          stopPolling();
        }
        return;
      }
      try {
        const snap = await window.pywebview.api.get_speech_status();
        applySpeechPhase(snap);
      } catch (_) {
        /* ignore */
      }
    }, 120);
  }

  function stopPolling() {
    if (pollTimer != null) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  async function toggleMic() {
    if (!apiReady() || busy) return;
    if (speechMode !== MODE_WHISPER) return;
    els.micBtn.disabled = true;
    try {
      // Optimistic UI for start
      if (speechPhase !== "recording") {
        speechPhase = "recording";
        document.body.dataset.speechPhase = "recording";
        setStatus("recording", "Recording");
        speechBusy = true;
        syncControls();
        startPolling();
      } else {
        setStatus("loading_whisper", "Loading Whisper");
        speechPhase = "loading_whisper";
        document.body.dataset.speechPhase = "loading_whisper";
        speechBusy = true;
        syncControls();
        startPolling();
      }
      const result = await window.pywebview.api.speech_toggle_record();
      applySpeechPhase(result);
      if (result && result.ok && result.text) {
        els.command.value = result.text;
        els.resultBadge.textContent = "Transcribed";
        els.resultBadge.dataset.tone = "ok";
        els.resultAction.textContent = "Review transcript";
        els.resultDetail.textContent = "Edit if needed, then press Enter or Run.";
        els.resultCommand.hidden = false;
        els.resultCommand.textContent = `“${result.text}”`;
        focusCommand();
      } else if (result && result.error && !result.cancelled) {
        els.resultBadge.textContent = "Error";
        els.resultBadge.dataset.tone = "err";
        els.resultAction.textContent = "Whisper";
        els.resultDetail.textContent = result.error;
      }
      if (!speechBusy) stopPolling();
    } catch (err) {
      speechBusy = false;
      speechPhase = "error";
      document.body.dataset.speechPhase = "error";
      setStatus("error", "Error");
      els.resultDetail.textContent = String(err && err.message ? err.message : err);
      stopPolling();
    } finally {
      syncControls();
    }
  }

  async function changeMode(mode) {
    if (!apiReady()) {
      applySpeechMode(mode);
      return;
    }
    try {
      const snap = await window.pywebview.api.set_speech_mode(mode);
      applySpeechMode(snap.mode || mode, snap.whisper_deps);
      applySpeechPhase(snap);
      els.dWorker.textContent = "none";
    } catch (err) {
      els.resultDetail.textContent = String(err && err.message ? err.message : err);
    }
  }

  function applyAlwaysListen(info) {
    if (!info) return;
    const enabled = !!info.enabled || !!info.always_listen_enabled;
    const phase = info.phase || info.always_listen_phase || (enabled ? "listening" : "disabled");
    const heard = info.last_text || info.always_listen_last_text || "";
    const engine = info.engine || info.always_listen_engine || "apple";
    const engineLabel = engine === "whisper" ? "MLX Whisper + VAD" : "Apple Speech";
    if (els.alwaysListen) els.alwaysListen.checked = enabled;
    if (els.alwaysListenMain) els.alwaysListenMain.checked = enabled;
    if (els.dAlways) els.dAlways.textContent = enabled ? `${phase}` : "off";
    if (els.alwaysLocale && info.locale) els.alwaysLocale.value = info.locale;
    if (els.alwaysOnDevice && typeof info.on_device === "boolean") {
      els.alwaysOnDevice.checked = !!info.on_device;
    } else if (els.alwaysOnDevice && typeof info.always_listen_on_device === "boolean") {
      els.alwaysOnDevice.checked = !!info.always_listen_on_device;
    }
    if (els.alwaysEngineApple) els.alwaysEngineApple.checked = engine === "apple";
    if (els.alwaysEngineWhisper) els.alwaysEngineWhisper.checked = engine === "whisper";
    if (els.enginePill) {
      els.enginePill.dataset.engine = engine;
      els.enginePill.textContent = engineLabel;
    }
    if (els.statusAlways) {
      const labels = {
        listening: "Listening",
        speech: "Hearing",
        transcribing: "Transcribing",
        loading_model: "Loading Whisper",
        starting: "Starting",
        recovering: "Recovering",
        processing: "Processing",
        wake: "Wake",
        capturing: "Capturing",
        error: "Error",
        cooldown: "Cooldown",
      };
      const phaseLabel = labels[phase] || "Listening";
      const textEl = document.getElementById("status-always-text");
      const label = `${phaseLabel} · ${engineLabel}`;
      if (textEl) textEl.textContent = label;
      else els.statusAlways.textContent = label;
      els.statusAlways.hidden = !enabled;
    }
    if (els.alwaysHint) {
      if (info.error) {
        els.alwaysHint.textContent = info.error;
      } else if (info.always_listen_binary_ok === false) {
        els.alwaysHint.textContent = "Listener binary missing — build native/VegaListener.";
      } else if (enabled && (info.extended_state === "capturing" || info.extended_state === "error")) {
        els.alwaysHint.textContent =
          "Extended capture — say “VEGA, he terminado” or use Send. “VEGA, cancela” discards.";
      } else if (enabled && heard) {
        els.alwaysHint.textContent = `Heard: ${heard}`;
      } else if (enabled) {
        els.alwaysHint.textContent =
          "Listening for “VEGA …”. Long prompts: “VEGA, escucha esto” then “VEGA, he terminado”.";
      } else {
        els.alwaysHint.textContent = "Off by default. Works in background via menu bar.";
      }
    }
    if (info.locale) applyContextLocaleCopy(info.locale);
    mascotAlways = {
      enabled,
      phase,
      wake_armed: !!info.wake_armed,
      extended_capturing:
        info.extended_state === "capturing" || phase === "capturing",
    };
    syncMascot();
    // Live transcript / extended capture are independent of #command focus.
    updateExtendedCapture(info);
    updateLiveTranscript(
      enabled,
      phase,
      heard,
      info.last_command || info.always_listen_last_command || "",
      info
    );
    if (
      enabled &&
      heard &&
      els.resultDetail &&
      (phase === "speech" || phase === "wake" || phase === "processing" || phase === "capturing")
    ) {
      if (els.resultBadge) els.resultBadge.textContent = phase;
      if (els.resultAction) {
        els.resultAction.textContent =
          phase === "capturing"
            ? "Capturing request"
            : phase === "wake"
              ? "Wake detected"
              : phase === "processing"
                ? "Answering…"
                : "Listening";
      }
    }
  }

  function formatCaptureTimer(seconds) {
    const s = Math.max(0, Math.floor(Number(seconds) || 0));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${m}:${String(r).padStart(2, "0")}`;
  }

  function extendedErrorLabel(code) {
    const key = String(code || "");
    if (key.includes("max_duration")) return "Time limit reached — Send or Cancel.";
    if (key.includes("max_chars")) return "Length limit reached — Send or Cancel.";
    if (key.includes("inactivity")) return "Paused too long — Send or Cancel.";
    if (key) return `Capture limit (${key}) — Send or Cancel.`;
    return "";
  }

  function updateExtendedCapture(info) {
    if (!els.extendedCapture) return;
    const state = String((info && info.extended_state) || "idle");
    const active = state === "capturing" || state === "error" || state === "submitting";
    els.extendedCapture.hidden = !active;
    if (!active) {
      if (els.extendedText) els.extendedText.textContent = "";
      if (els.extendedPartial) {
        els.extendedPartial.textContent = "";
        els.extendedPartial.hidden = true;
      }
      if (els.extendedError) {
        els.extendedError.textContent = "";
        els.extendedError.hidden = true;
      }
      return;
    }
    if (els.extendedPill) {
      els.extendedPill.textContent = state === "error" ? "Limit" : "Capturing";
    }
    if (els.extendedTimer) {
      els.extendedTimer.textContent = formatCaptureTimer(info.extended_elapsed_s);
    }
    if (els.extendedText) {
      els.extendedText.textContent = info.extended_text || "";
    }
    const partial = (info.extended_partial || "").trim();
    if (els.extendedPartial) {
      els.extendedPartial.textContent = partial;
      els.extendedPartial.hidden = !partial;
    }
    const err = extendedErrorLabel(info.extended_error);
    if (els.extendedError) {
      els.extendedError.textContent = err;
      els.extendedError.hidden = !err;
    }
  }

  async function extendedVoiceSend() {
    if (!window.pywebview || !window.pywebview.api) return;
    try {
      const snap = await window.pywebview.api.extended_voice_finish();
      applyAlwaysListen(snap || {});
    } catch (err) {
      if (els.resultDetail) {
        els.resultDetail.textContent = String(err && err.message ? err.message : err);
      }
    }
  }

  async function extendedVoiceCancel() {
    if (!window.pywebview || !window.pywebview.api) return;
    try {
      const snap = await window.pywebview.api.extended_voice_cancel();
      applyAlwaysListen(snap || {});
    } catch (err) {
      if (els.resultDetail) {
        els.resultDetail.textContent = String(err && err.message ? err.message : err);
      }
    }
  }

  function updateLiveTranscript(enabled, phase, heard, lastCommand, info) {
    if (!els.liveTranscript || !els.liveTranscriptText) return;
    if (!enabled) {
      els.liveTranscript.hidden = true;
      els.liveTranscriptText.textContent = "";
      return;
    }
    const extState = info && info.extended_state;
    if (extState === "capturing" || extState === "error" || extState === "submitting") {
      // Extended chrome owns the capture UI; keep a compact hearing line optional.
      els.liveTranscript.hidden = true;
      return;
    }
    const kickers = {
      speech: "Hearing",
      listening: "Heard",
      wake: "Wake",
      processing: "Running",
      capturing: "Capturing",
      cooldown: "Wait",
      recovering: "Recovering",
      transcribing: "Transcribing",
      loading_model: "Loading",
      starting: "Starting",
      error: "Error",
    };
    const show = !!(heard || lastCommand || phase === "processing" || phase === "wake");
    els.liveTranscript.hidden = !show;
    els.liveTranscript.dataset.phase = phase || "listening";
    if (els.liveTranscriptKicker) {
      els.liveTranscriptKicker.textContent = kickers[phase] || "Heard";
    }
    let line = heard || "";
    if ((phase === "wake" || phase === "processing") && lastCommand) {
      line = lastCommand;
    }
    els.liveTranscriptText.textContent = line;
  }

  function contextLangFromLocale(locale) {
    return "en";
  }

  function applyContextLocaleCopy(locale) {
    const lang = contextLangFromLocale(locale);
    const copy = CONTEXT_COPY[lang] || CONTEXT_COPY.en;
    if (els.contextEnabledLabel) els.contextEnabledLabel.textContent = copy.enabledLabel;
    if (els.contextRetentionLabel) els.contextRetentionLabel.textContent = copy.retentionLabel;
    if (els.generativeModelLabel) els.generativeModelLabel.textContent = copy.generativeModelLabel;
    if (els.generativeModelHint && els.generativeModelHint.dataset) {
      const key = document.documentElement.lang === "es" ? "es" : "en";
      const hint = els.generativeModelHint.getAttribute("data-" + key);
      if (hint) els.generativeModelHint.textContent = hint;
    }

    if (els.contextClearBtn) els.contextClearBtn.textContent = copy.clearBtn;
    if (els.contextPrivacyHint) {
      const text = els.contextPrivacyHint.getAttribute(`data-${lang}`);
      if (text) els.contextPrivacyHint.textContent = text;
    }
    applyVemaLocaleCopy(lang);
  }

  function applyVemaLocaleCopy(lang) {
    const copy = VEMA_COPY[lang] || VEMA_COPY.en;
    if (els.vemaEnabledLabel) els.vemaEnabledLabel.textContent = copy.enabledLabel;
    if (els.vemaDryRunLabel) els.vemaDryRunLabel.textContent = copy.dryRunLabel;
    if (els.vemaModelLabel) els.vemaModelLabel.textContent = copy.modelLabel;
    if (els.vemaTransportLabel) els.vemaTransportLabel.textContent = copy.transportLabel;
    if (els.vemaOllamaModel) els.vemaOllamaModel.placeholder = copy.modelPlaceholder;
    if (els.vemaPrivacyHint) {
      const text = els.vemaPrivacyHint.getAttribute(`data-${lang}`);
      if (text) els.vemaPrivacyHint.textContent = text;
    }
    if (els.vemaModelHint) {
      const text = els.vemaModelHint.getAttribute(`data-${lang}`);
      if (text) els.vemaModelHint.textContent = text;
    }
  }

  function applyContextSettings(info) {
    if (!info) return;
    if (els.contextEnabled) els.contextEnabled.checked = !!info.enabled;
    if (els.contextRetention && info.retention_minutes != null) {
      const minutes = String(info.retention_minutes);
      const opt = Array.from(els.contextRetention.options).find((o) => o.value === minutes);
      if (opt) {
        els.contextRetention.value = minutes;
      } else {
        // Closest allowed preset if config has a non-listed value.
        const allowed = [5, 15, 30, 60];
        const n = Number(info.retention_minutes);
        const closest = allowed.reduce((best, cur) =>
          Math.abs(cur - n) < Math.abs(best - n) ? cur : best
        );
        els.contextRetention.value = String(closest);
      }
    }
  }

  function applyTtsSettings(info) {
    if (!info) return;
    if (els.ttsEnabled) els.ttsEnabled.checked = !!info.enabled;
  }

  function applyVemaSettings(info) {
    if (!info) return;
    if (els.vemaEnabled) els.vemaEnabled.checked = !!info.enabled;
    if (els.vemaDryRun) els.vemaDryRun.checked = !!info.dry_run;
    if (els.vemaOllamaModel && info.ollama_model != null) {
      const want = String(info.ollama_model);
      if (![...els.vemaOllamaModel.options].some((o) => o.value === want)) {
        const opt = document.createElement("option");
        opt.value = want;
        opt.textContent = want || "(empty = context model)";
        els.vemaOllamaModel.appendChild(opt);
      }
      els.vemaOllamaModel.value = want;
    }
    if (els.vemaTransportValue && info.transport) {
      els.vemaTransportValue.textContent = String(info.transport);
    }
  }

  window.vegaAlwaysListen = applyAlwaysListen;

  window.vegaAlwaysResult = function (payload) {
    if (!payload) return;
    const seq = Number(payload.always_result_seq || 0);
    if (seq && seq === lastAlwaysResultSeq) return;
    if (seq) lastAlwaysResultSeq = seq;
    const autoText = String(payload.transcript || "").trim();
    if (autoText) {
      lastAutoCommand = autoText;
      lastAutoAt = Date.now();
    }
    const gen = beginResponseGeneration();
    lastAppliedGeneration = gen;
    applyOutcome({ ...payload, from_always_listen: true }, gen);
    startTtsPlaybackPoll();
  };


  // —— Presentation (Interaction ↔ Companion) ——————————————————————
  const PRES = {
    INTERACTION: "interaction",
    COLLAPSING: "collapsing",
    COMPANION: "companion",
    EXPANDING: "expanding",
  };
  let presentationMode = PRES.INTERACTION;
  let presentationTimer = null;
  let presentationMenuTimer = null;
  let companionDragMoved = false;
  let interactionDocumentTitle = document.title || "VEGA";
  let companionPtr = null;
  let openSettingsAfterExpand = false;

  function prefersReducedMotion() {
    try {
      if (mascot && mascot.getPrefs && mascot.getPrefs().reducedMotion) return true;
      return !!(
        window.matchMedia &&
        window.matchMedia("(prefers-reduced-motion: reduce)").matches
      );
    } catch (_) {
      return false;
    }
  }

  function setPresentationDom(mode) {
    presentationMode = mode;
    document.body.setAttribute("data-presentation", mode);
    document.body.classList.toggle("reduced-motion", prefersReducedMotion());
    const compact = mode === PRES.COMPANION || mode === PRES.COLLAPSING;
    // Compact uses explicit px size (centered geometry); Interaction keeps 1.
    document.documentElement.style.setProperty(
      "--active-mascot-scale",
      compact ? "1" : "1"
    );
    if (els.mascotSlot) {
      // Avoid native tooltip chip ("VEGA") sitting on the companion face.
      els.mascotSlot.title = compact ? "" : "VEGA";
    }
    if (compact) {
      if (document.title.trim()) interactionDocumentTitle = document.title;
      document.title = " ";
    } else if (interactionDocumentTitle) {
      document.title = interactionDocumentTitle;
    }
  }

  function settledCompanion() {
    return presentationMode === PRES.COMPANION;
  }

  function inFlight() {
    return (
      presentationMode === PRES.COLLAPSING ||
      presentationMode === PRES.EXPANDING
    );
  }

  async function requestPresentation(wantCompanion) {
    if (!apiReady() || !window.pywebview.api.begin_presentation_transition) {
      // Offline / browser preview: DOM-only toggle.
      setPresentationDom(wantCompanion ? PRES.COMPANION : PRES.INTERACTION);
      return;
    }
    if (presentationTimer != null) {
      clearTimeout(presentationTimer);
      presentationTimer = null;
    }
    const reduced = prefersReducedMotion();
    setPresentationDom(wantCompanion ? PRES.COLLAPSING : PRES.EXPANDING);
    if (wantCompanion && settingsOpen) setSettingsOpen(false);
    let info = null;
    try {
      info = await window.pywebview.api.begin_presentation_transition(
        !!wantCompanion,
        reduced
      );
    } catch (_) {
      setPresentationDom(wantCompanion ? PRES.COMPANION : PRES.INTERACTION);
      return;
    }
    if (info && info.noop) {
      setPresentationDom(wantCompanion ? PRES.COMPANION : PRES.INTERACTION);
      return;
    }
    const ms = Math.max(0, Number((info && info.duration_ms) || 480));
    presentationTimer = setTimeout(async () => {
      presentationTimer = null;
      try {
        if (window.pywebview.api.complete_presentation_transition) {
          await window.pywebview.api.complete_presentation_transition(
            !!wantCompanion
          );
        }
      } catch (_) {
        /* ignore */
      }
      setPresentationDom(wantCompanion ? PRES.COMPANION : PRES.INTERACTION);
      if (!wantCompanion && openSettingsAfterExpand) {
        openSettingsAfterExpand = false;
        openSettings();
      }
      if (!wantCompanion) focusCommand();
    }, ms);
  }

  function togglePresentation() {
    const wantCompanion =
      presentationMode === PRES.INTERACTION ||
      presentationMode === PRES.EXPANDING;
    requestPresentation(wantCompanion);
  }

  function expandPresentation(openSettingsToo) {
    if (openSettingsToo) openSettingsAfterExpand = true;
    if (
      presentationMode === PRES.INTERACTION ||
      presentationMode === PRES.EXPANDING
    ) {
      if (openSettingsAfterExpand) {
        openSettingsAfterExpand = false;
        openSettings();
      }
      return;
    }
    requestPresentation(false);
  }

  function collapsePresentation() {
    if (
      presentationMode === PRES.COMPANION ||
      presentationMode === PRES.COLLAPSING
    ) {
      return;
    }
    requestPresentation(true);
  }

  function applyPresentationBootstrap(pres) {
    if (!pres) return;
    const mode =
      String(pres.mode || PRES.INTERACTION).toLowerCase() === PRES.COMPANION
        ? PRES.COMPANION
        : PRES.INTERACTION;
    if (pres.companion_mascot_scale) {
      document.documentElement.style.setProperty(
        "--companion-mascot-scale",
        String(pres.companion_mascot_scale)
      );
      // Interaction header mascot ≈ 130px; compact size ≈ scale × 130.
      const px = Math.round(130 * Number(pres.companion_mascot_scale));
      if (px > 0) {
        document.documentElement.style.setProperty(
          "--companion-mascot-size",
          `${px}px`
        );
      }
    }
    if (pres.corner_radius) {
      document.documentElement.style.setProperty(
        "--companion-radius",
        `${pres.corner_radius}px`
      );
    }
    if (pres.transition_ms) {
      document.documentElement.style.setProperty(
        "--presentation-ms",
        `${pres.transition_ms}ms`
      );
    }
    setPresentationDom(mode);
  }

  function startPresentationMenuPoll() {
    if (presentationMenuTimer != null) return;
    presentationMenuTimer = setInterval(async () => {
      if (!apiReady() || !window.pywebview.api.poll_presentation_menu_action) {
        return;
      }
      try {
        const snap = await window.pywebview.api.poll_presentation_menu_action();
        const action = snap && snap.action;
        if (!action) return;
        if (action === "expand") expandPresentation(false);
        else if (action === "settings") expandPresentation(true);
        else if (action === "aot") {
          /* Always on Top toggled in Python; nothing else required. */
        }
      } catch (_) {
        /* ignore */
      }
    }, 400);
  }

  function bindPresentationControls() {
    if (els.companionBtn) {
      els.companionBtn.addEventListener("click", () => {
        collapsePresentation();
      });
    }
    // companion-expand-btn is intentionally not bound in Companion (mascot-only).

    const slot = els.mascotSlot;
    if (slot) {
      let companionClickTimer = null;
      let companionNativeDrag = false;
      slot.addEventListener("pointerdown", (ev) => {
        if (!settledCompanion() && !inFlight()) return;
        if (ev.button != null && ev.button !== 0) return;
        companionDragMoved = false;
        companionNativeDrag = false;
        companionPtr = { x: ev.clientX, y: ev.clientY };
      });
      slot.addEventListener("pointermove", (ev) => {
        if (!companionPtr || companionNativeDrag) return;
        const dx = ev.clientX - companionPtr.x;
        const dy = ev.clientY - companionPtr.y;
        if (dx * dx + dy * dy <= 16) return;
        companionDragMoved = true;
        companionNativeDrag = true;
        if (
          apiReady() &&
          window.pywebview.api.begin_companion_window_drag
        ) {
          try {
            window.pywebview.api.begin_companion_window_drag();
          } catch (_) {
            /* ignore */
          }
        }
      });
      slot.addEventListener("pointerup", () => {
        const wasDrag = companionDragMoved;
        companionPtr = null;
        companionNativeDrag = false;
        if (settledCompanion() && wasDrag) {
          if (
            apiReady() &&
            window.pywebview.api.persist_companion_position
          ) {
            window.pywebview.api.persist_companion_position().catch(() => {});
          }
          return;
        }
        // Single tap expands (dblclick is unreliable on WKWebView + canvas).
        if (settledCompanion() && !wasDrag) {
          if (companionClickTimer) clearTimeout(companionClickTimer);
          companionClickTimer = setTimeout(() => {
            companionClickTimer = null;
            expandPresentation(false);
          }, 220);
        }
      });
      slot.addEventListener("dblclick", (ev) => {
        if (companionClickTimer) {
          clearTimeout(companionClickTimer);
          companionClickTimer = null;
        }
        if (companionDragMoved) return;
        if (!settledCompanion() && presentationMode !== PRES.COLLAPSING) return;
        ev.preventDefault();
        expandPresentation(false);
      });
      slot.addEventListener("contextmenu", (ev) => {
        if (!settledCompanion() && presentationMode !== PRES.COLLAPSING) return;
        ev.preventDefault();
        if (apiReady() && window.pywebview.api.show_companion_menu) {
          window.pywebview.api.show_companion_menu().catch(() => {});
        }
      });
    }

    document.addEventListener("keydown", (event) => {
      const meta = event.metaKey || event.ctrlKey;
      // Expand Companion: Escape or ⌘⇧E
      if (
        (event.key === "Escape" ||
          (meta && event.shiftKey && event.key.toLowerCase() === "e")) &&
        (settledCompanion() || presentationMode === PRES.COLLAPSING)
      ) {
        event.preventDefault();
        expandPresentation(false);
        return;
      }
      // Collapse: ⌘⇧C
      if (
        meta &&
        event.shiftKey &&
        event.key.toLowerCase() === "c" &&
        (presentationMode === PRES.INTERACTION ||
          presentationMode === PRES.EXPANDING)
      ) {
        event.preventDefault();
        collapsePresentation();
      }
    });

    startPresentationMenuPoll();
  }


  function ensureWaveform() {
    const root = document.getElementById("waveform");
    if (!root || root.childElementCount) return;
    for (let i = 0; i < 26; i += 1) {
      const bar = document.createElement("span");
      root.appendChild(bar);
    }
  }

  function paintWaveform(state) {
    ensureWaveform();
    const root = document.getElementById("waveform");
    if (!root) return;
    const active = state === "speaking" || state === "listening" || state === "recording";
    Array.from(root.children).forEach((bar, idx) => {
      const mid = 11;
      const dist = Math.abs(idx - mid);
      const base = active ? Math.max(8, 26 - dist * 1.6) : Math.max(6, 16 - dist * 0.7);
      bar.style.height = base + "px";
    });
  }

  async function refreshMemoryGlance() {
    if (!apiReady() || !window.pywebview.api.get_memory_glance) return;
    try {
      const info = await window.pywebview.api.get_memory_glance();
      const strip = document.getElementById("memory-strip");
      if (!strip) return;
      if (!info || !info.ok) {
        strip.hidden = true;
        return;
      }
      strip.hidden = false;
      const used = document.getElementById("memory-used");
      const avail = document.getElementById("memory-available");
      const fill = document.getElementById("memory-bar-fill");
      if (used) used.textContent = (info.used_gib != null ? info.used_gib + " GiB used" : "n/a");
      if (avail) avail.textContent = (info.available_gib != null ? info.available_gib + " GiB available" : "n/a");
      if (fill && info.total_bytes && info.used_bytes) {
        const pct = Math.max(0, Math.min(100, (info.used_bytes / info.total_bytes) * 100));
        fill.style.width = pct.toFixed(1) + "%";
      }
    } catch (e) {}
  }

  async function bootstrap() {
    if (!apiReady()) return;
    try {
      const info = await window.pywebview.api.bootstrap();
      const diagBanner = document.getElementById("core-diag-banner");
      if (diagBanner) {
        const on = Boolean(info && info.core_diag);
        diagBanner.hidden = !on;
        diagBanner.textContent = on
          ? ("Diagnostics ON" + (info.core_diag_run_id ? " · " + info.core_diag_run_id : ""))
          : "";
      }
      if (info.version_label) {
        if (els.appVersion) els.appVersion.textContent = info.version_label;
        const sv = document.getElementById("settings-version");
        if (sv && info.version_label) sv.textContent = info.version_label;
        if (els.dVersion) els.dVersion.textContent = info.version_label;
        document.title = `VEGA ${info.version_label}`;
      }
      if (!info) return;
      els.dOllaya.textContent = info.ollaya_label || "—";
      if (els.dChatModel) els.dChatModel.textContent = info.generative_model || "—";
      refreshMemoryGlance();
      refreshGenerativeModelSettings();
      if (els.dLlm) els.dLlm.textContent = info.generative_model || "—";
      els.dModel.textContent = info.model_label || "—";
      els.dThreshold.textContent =
        info.threshold == null ? "—" : String(info.threshold);
      applySpeechMode(info.speech_mode || MODE_DICTATION, info.whisper_deps);
      applyAlwaysListen({
        enabled: info.always_listen_enabled,
        phase: info.always_listen_phase,
        locale: info.always_listen_locale,
        on_device: info.always_listen_on_device,
        engine: info.always_listen_engine,
        always_listen_binary_ok: info.always_listen_binary_ok,
      });
      applyContextSettings({
        enabled: info.context_enabled,
        retention_minutes: info.context_retention_minutes,
        fragment_count: info.context_fragment_count,
      });
      applyVemaSettings({
        enabled: info.vema_enabled,
        dry_run: info.vema_dry_run,
        ollama_model: info.vema_ollama_model,
        transport: info.vema_transport,
      });
      applyTtsSettings({
        enabled: info.tts_enabled,
      });
      applyPresentationBootstrap(info.presentation);
      els.dWorker.textContent = info.worker_pid ? `pid ${info.worker_pid}` : "none";
      if (info.ollaya_ok === false) {
        setStatus("error", "Ollaya offline");
      } else if (info.model_ok === false) {
        setStatus("error", "Model missing");
      } else {
        setStatus("ready", "Ready");
      }
    } catch (err) {
      els.dOllaya.textContent = `error: ${err}`;
      setStatus("error", "Error");
    }
  }

  els.command.addEventListener("input", () => {
    lastEditAt = performance.now();
    if (submitTimer != null) scheduleSubmit();
  });

  els.command.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      lastEditAt = performance.now();
      scheduleSubmit();
    }
  });

  els.runBtn.addEventListener("click", () => {
    lastEditAt = performance.now();
    scheduleSubmit();
  });

  els.cancelBtn.addEventListener("click", () => {
    cancel();
  });

  if (els.extendedSendBtn) {
    els.extendedSendBtn.addEventListener("click", () => {
      extendedVoiceSend();
    });
  }
  if (els.extendedCancelBtn) {
    els.extendedCancelBtn.addEventListener("click", () => {
      extendedVoiceCancel();
    });
  }

  els.micBtn.addEventListener("click", () => {
    toggleMic();
  });

  els.modeDictation.addEventListener("change", () => {
    if (els.modeDictation.checked) changeMode(MODE_DICTATION);
  });
  els.modeWhisper.addEventListener("change", () => {
    if (els.modeWhisper.checked) changeMode(MODE_WHISPER);
  });

  els.detailsToggle.addEventListener("click", () => {
    setDetailsOpen(!detailsOpen);
  });

  async function openSettings() {
    setSettingsOpen(true);
    if (!apiReady()) return;
    try {
      const snap = await window.pywebview.api.get_speech_status();
      applySpeechMode(snap.mode || MODE_DICTATION, snap.whisper_deps);
      applySpeechPhase(snap);
    } catch (_) {
      /* ignore */
    }
    try {
      const ctx = await window.pywebview.api.get_context_settings();
      applyContextSettings(ctx);
    } catch (_) {
      /* ignore */
    }
    try {
      await refreshGenerativeModelSettings();
    } catch (_) {
      /* ignore */
    }
  }


  document.querySelectorAll(".settings-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      setSettingsPane(btn.getAttribute("data-pane") || "general");
    });
  });

  els.settingsBtn.addEventListener("click", () => {
    if (settingsOpen) setSettingsOpen(false);
    else openSettings();
  });

  els.settingsClose.addEventListener("click", () => {
    setSettingsOpen(false);
    focusCommand();
  });

  
  const pickerBtn = document.getElementById("model-picker-btn");
  const pickerList = document.getElementById("model-picker-list");
  if (pickerBtn && pickerList) {
    pickerBtn.addEventListener("click", () => {
      const open = pickerList.hidden;
      pickerList.hidden = !open;
      pickerBtn.setAttribute("aria-expanded", open ? "true" : "false");
      if (!pickerList.hidden) pickerBtn.setAttribute("aria-expanded", "true");
    });
  }
  const applyBtn = document.getElementById("model-apply-btn");
  const cancelModelBtn = document.getElementById("model-cancel-btn");
  const applyStatus = document.getElementById("model-apply-status");
  if (cancelModelBtn) {
    cancelModelBtn.addEventListener("click", async () => {
      modelDraft = modelCommitted;
      if (pickerList) pickerList.hidden = false;
      await refreshGenerativeModelSettings();
      if (applyStatus) {
        applyStatus.hidden = false;
        applyStatus.textContent = "Selection restored. Active model unchanged.";
      }
    });
  }
  if (applyBtn) {
    applyBtn.addEventListener("click", async () => {
      if (!apiReady() || !window.pywebview.api.apply_generative_model) return;
      const want = modelDraft || (els.generativeModel && els.generativeModel.value) || "";
      if (applyStatus) {
        applyStatus.hidden = false;
        applyStatus.textContent = "Loading model…";
      }
      try {
        const info = await window.pywebview.api.apply_generative_model(want);
        if (info && info.error) {
          if (applyStatus) applyStatus.textContent = info.error;
          modelDraft = modelCommitted;
          applyGenerativeModelSettings(info);
          return;
        }
        modelCommitted = String((info && info.selected) || want);
        modelDraft = modelCommitted;
        applyGenerativeModelSettings(info);
        if (applyStatus) applyStatus.textContent = "Model applied.";
      } catch (e) {
        if (applyStatus) applyStatus.textContent = String(e && e.message ? e.message : e);
      }
    });
  }
  const initRetry = document.getElementById("init-retry");
  if (initRetry) {
    initRetry.addEventListener("click", async () => {
      try { await window.pywebview.api.model_startup_retry(); } catch (e) {}
    });
  }

  els.settingsBackdrop.addEventListener("click", () => {
    setSettingsOpen(false);
    focusCommand();
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && settingsOpen) {
      setSettingsOpen(false);
      focusCommand();
    }
  });

  window.addEventListener("pywebviewready", () => {
  
  let alwaysPollTimer = null;

  function stopAlwaysPoll() {
    if (alwaysPollTimer != null) {
      clearInterval(alwaysPollTimer);
      alwaysPollTimer = null;
    }
  }

  function startAlwaysPoll() {
    if (alwaysPollTimer != null) return;
    alwaysPollTimer = setInterval(async () => {
      if (!apiReady()) return;
      try {
        const info = await window.pywebview.api.get_always_listen();
        applyAlwaysListen(info);
        if (window.pywebview.api.get_tts_playback) {
          try {
            const tts = await window.pywebview.api.get_tts_playback();
            applyTtsPlayback(tts);
            if (tts && tts.speaking_playback) startTtsPlaybackPoll();
          } catch (_e) { /* ignore */ }
        }
        if (info && info.last_result && window.vegaAlwaysResult) {
          const seq = Number(info.always_result_seq || info.last_result.always_result_seq || 0);
          if (!seq || seq !== lastAlwaysResultSeq) {
            window.vegaAlwaysResult(info.last_result);
          }
        }
        if (info && info.enabled === false && info.phase === "error") {
          stopAlwaysPoll();
        }
        if (info && info.enabled === false && els.alwaysListen && els.alwaysListen.checked) {
          els.alwaysListen.checked = false;
          stopAlwaysPoll();
        }
      } catch (_) {
        /* ignore transient poll errors */
      }
    }, 400);
  }



  async function setAlwaysEngine(engine) {
    if (!apiReady()) return;
    try {
      const info = await window.pywebview.api.set_always_listen_engine(engine);
      applyAlwaysListen(info);
    } catch (err) {
      if (els.alwaysHint) els.alwaysHint.textContent = String(err);
    }
  }

  if (els.alwaysEngineApple) {
    els.alwaysEngineApple.addEventListener("change", () => {
      if (els.alwaysEngineApple.checked) setAlwaysEngine("apple");
    });
  }
  if (els.alwaysEngineWhisper) {
    els.alwaysEngineWhisper.addEventListener("change", () => {
      if (els.alwaysEngineWhisper.checked) setAlwaysEngine("whisper");
    });
  }

  if (els.alwaysLocale) {
    els.alwaysLocale.addEventListener("change", async () => {
      if (!apiReady()) return;
      try {
        const info = await window.pywebview.api.set_always_listen_locale(els.alwaysLocale.value);
        applyAlwaysListen(info);
      } catch (err) {
        if (els.alwaysHint) els.alwaysHint.textContent = String(err);
      }
    });
  }

  if (els.alwaysOnDevice) {
    els.alwaysOnDevice.addEventListener("change", async () => {
      if (!apiReady()) return;
      try {
        const info = await window.pywebview.api.set_always_listen_on_device(!!els.alwaysOnDevice.checked);
        applyAlwaysListen(info);
      } catch (err) {
        if (els.alwaysHint) els.alwaysHint.textContent = String(err);
      }
    });
  }

  async function toggleAlwaysListen(enabled, sourceEl) {
    if (!apiReady()) return;
    // Keep both switches visually in sync while the request runs.
    if (els.alwaysListen) els.alwaysListen.checked = enabled;
    if (els.alwaysListenMain) els.alwaysListenMain.checked = enabled;
    try {
      const info = await window.pywebview.api.set_always_listen(enabled);
      applyAlwaysListen(info);
      if (enabled && !(info && info.error)) {
        startAlwaysPoll();
      } else {
        stopAlwaysPoll();
      }
      if (info && info.error) {
        if (els.alwaysListen) els.alwaysListen.checked = false;
        if (els.alwaysListenMain) els.alwaysListenMain.checked = false;
        stopAlwaysPoll();
      }
    } catch (err) {
      if (els.alwaysListen) els.alwaysListen.checked = false;
      if (els.alwaysListenMain) els.alwaysListenMain.checked = false;
      stopAlwaysPoll();
      if (els.alwaysHint) els.alwaysHint.textContent = String(err);
      if (sourceEl === els.alwaysListenMain && els.resultDetail) {
        els.resultDetail.textContent = String(err);
      }
    }
  }

  function flashContextStatus(message) {
    if (!els.contextClearStatus) return;
    els.contextClearStatus.hidden = !message;
    els.contextClearStatus.textContent = message || "";
  }

  if (els.contextEnabled) {
    els.contextEnabled.addEventListener("change", async () => {
      if (!apiReady()) return;
      const want = !!els.contextEnabled.checked;
      try {
        const info = await window.pywebview.api.set_context_enabled(want);
        applyContextSettings(info);
        const lang = contextLangFromLocale(
          els.alwaysLocale ? els.alwaysLocale.value : "en_US"
        );
        const copy = CONTEXT_COPY[lang] || CONTEXT_COPY.en;
        if (!want) flashContextStatus(copy.offClears);
        else flashContextStatus("");
      } catch (err) {
        els.contextEnabled.checked = false;
        flashContextStatus(String(err));
      }
    });
  }

  if (els.contextRetention) {
    els.contextRetention.addEventListener("change", async () => {
      if (!apiReady()) return;
      try {
        const info = await window.pywebview.api.set_context_retention_minutes(
          Number(els.contextRetention.value)
        );
        applyContextSettings(info);
      } catch (err) {
        flashContextStatus(String(err));
      }
    });
  }

  if (els.contextClearBtn) {
    els.contextClearBtn.addEventListener("click", async () => {
      if (!apiReady()) return;
      try {
        const info = await window.pywebview.api.clear_context();
        applyContextSettings(info);
        const lang = contextLangFromLocale(
          els.alwaysLocale ? els.alwaysLocale.value : "en_US"
        );
        const copy = CONTEXT_COPY[lang] || CONTEXT_COPY.en;
        flashContextStatus(copy.cleared);
      } catch (err) {
        flashContextStatus(String(err));
      }
    });
  }

  if (els.ttsEnabled) {
    els.ttsEnabled.addEventListener("change", async () => {
      if (!apiReady()) return;
      const want = !!els.ttsEnabled.checked;
      try {
        const info = await window.pywebview.api.set_tts_enabled(want);
        applyTtsSettings(info);
      } catch (err) {
        els.ttsEnabled.checked = false;
      }
    });
  }

  if (els.vemaEnabled) {
    els.vemaEnabled.addEventListener("change", async () => {
      if (!apiReady()) return;
      const want = !!els.vemaEnabled.checked;
      try {
        const info = await window.pywebview.api.set_vema_enabled(want);
        applyVemaSettings(info);
      } catch (err) {
        els.vemaEnabled.checked = false;
      }
    });
  }

  if (els.vemaDryRun) {
    els.vemaDryRun.addEventListener("change", async () => {
      if (!apiReady()) return;
      try {
        const info = await window.pywebview.api.set_vema_dry_run(!!els.vemaDryRun.checked);
        applyVemaSettings(info);
      } catch (err) {
        els.vemaDryRun.checked = false;
      }
    });
  }

  if (els.vemaOllamaModel) {
    const persistVemaModel = async () => {
      if (!apiReady()) return;
      try {
        const info = await window.pywebview.api.set_vema_ollama_model(
          els.vemaOllamaModel.value || ""
        );
        applyVemaSettings(info);
      } catch (_err) {
        /* keep typed value; next blur retries */
      }
    };
    els.vemaOllamaModel.addEventListener("change", persistVemaModel);
    els.vemaOllamaModel.addEventListener("blur", persistVemaModel);
  }


  function syncExecSeg() {
    const on = !!(els.execute && els.execute.checked);
    const prev = document.getElementById("mode-preview");
    const exe = document.getElementById("mode-execute");
    if (prev) prev.setAttribute("aria-pressed", on ? "false" : "true");
    if (exe) exe.setAttribute("aria-pressed", on ? "true" : "false");
    syncMascot();
  }

  function initMascot() {
    if (mascot || !window.VegaMascot) return;
    const slot = document.getElementById("mascot-slot");
    if (!slot) return;
    mascot = window.VegaMascot.mount(slot);
    const prefs = mascot.getPrefs();
    const en = document.getElementById("mascot-enabled");
    const amb = document.getElementById("mascot-ambient");
    const red = document.getElementById("mascot-reduced-motion");
    if (en) en.checked = !!prefs.enabled;
    if (amb) amb.checked = !!prefs.ambient;
    if (red) red.checked = !!prefs.reducedMotion;
    if (en) {
      en.addEventListener("change", () => {
        mascot.setPrefs({ enabled: !!en.checked });
      });
    }
    if (amb) {
      amb.addEventListener("change", () => {
        mascot.setPrefs({ ambient: !!amb.checked });
      });
    }
    if (red) {
      red.addEventListener("change", () => {
        mascot.setPrefs({ reducedMotion: !!red.checked });
      });
    }
    const preview = document.getElementById("mascot-preview-state");
    if (preview) {
      preview.addEventListener("change", () => {
        const v = preview.value || null;
        mascot.setForceState(v);
        // Speaking in preview sets force only — no TTS / mic / LLM side effects.
      });
    }
    document.querySelectorAll("[data-gesture]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (preview) preview.value = "";
        mascot.setForceState(null);
        mascot.triggerGesture(btn.getAttribute("data-gesture") || "blink");
      });
    });
    syncMascot();
  }

  initMascot();
  bindPresentationControls();
  document.body.setAttribute("data-presentation", presentationMode);

  const modePreview = document.getElementById("mode-preview");
  const modeExecute = document.getElementById("mode-execute");
  if (modePreview) {
    modePreview.addEventListener("click", () => {
      if (els.execute) els.execute.checked = false;
      syncExecSeg();
    });
  }
  if (modeExecute) {
    modeExecute.addEventListener("click", () => {
      if (els.execute) els.execute.checked = true;
      syncExecSeg();
    });
  }
  syncExecSeg();

  if (els.alwaysListen) {
    els.alwaysListen.addEventListener("change", () => {
      toggleAlwaysListen(!!els.alwaysListen.checked, els.alwaysListen);
    });
  }

  if (els.alwaysListenMain) {
    els.alwaysListenMain.addEventListener("change", () => {
      toggleAlwaysListen(!!els.alwaysListenMain.checked, els.alwaysListenMain);
    });
  }

  bootstrap();
    focusCommand();
  });

  if (apiReady()) {
    bootstrap();
    focusCommand();
  } else {
    focusCommand();
  }

  if (els.vemaConfirmBtn) {
    els.vemaConfirmBtn.addEventListener("click", async () => {
      if (!apiReady() || !window.pywebview.api.vema_confirm) return;
      try {
        const res = await window.pywebview.api.vema_confirm(vemaSelectedOrdinal);
        if (res) {
          renderVemaConfirmation(res);
          if (typeof setResponseFromOutcome === "function") setResponseFromOutcome(res);
          else if (els.responseBody) {
            els.responseBody.textContent = res.response_text || res.result_text || "";
          }
        }
      } catch (e) {}
    });
  }
  if (els.vemaRejectBtn) {
    els.vemaRejectBtn.addEventListener("click", async () => {
      if (!apiReady() || !window.pywebview.api.vema_reject) return;
      try {
        const res = await window.pywebview.api.vema_reject();
        if (res) {
          renderVemaConfirmation(res);
          if (els.responseBody) {
            els.responseBody.textContent = res.response_text || res.result_text || "";
          }
        }
      } catch (e) {}
    });
  }

})();

try { window.addEventListener('pywebviewready', () => { modelStartup.start(); }); } catch (e) {}
