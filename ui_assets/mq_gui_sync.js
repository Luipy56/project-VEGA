/**
 * VEGA 0.0.127 — MQ sync, S/N idempotency, cancellation presentation.
 * Loaded before app.js. Keep decision logic here so tests can mirror it.
 */
(function (global) {
  "use strict";

  /**
   * Whether an MQ outcome may update the main RESPONSE panel.
   * Stale outcomes from a previous request must not overwrite the active turn.
   */
  function shouldApplyMqOutcome(activeMqRequestId, outcomeMqRequestId, queueHasWork) {
    const active = activeMqRequestId == null || activeMqRequestId === ""
      ? null
      : String(activeMqRequestId);
    const outcome = outcomeMqRequestId == null || outcomeMqRequestId === ""
      ? null
      : String(outcomeMqRequestId);
    if (!outcome) {
      // Legacy payloads without mq_request_id: only apply when queue is idle.
      return !queueHasWork;
    }
    if (active && outcome !== active) {
      return false;
    }
    return true;
  }

  /**
   * Status label after a turn outcome, given remaining queue/speech work.
   * Must not report Ready while another turn is active or audio is playing.
   */
  function statusAfterOutcome(state, queueHasWork, speakingOrSynth) {
    const st = String(state || "").toLowerCase();
    // Next active / speaking always wins over a terminal cancel/error label.
    if (queueHasWork || speakingOrSynth) {
      if (speakingOrSynth) {
        return { key: "speaking", label: "Speaking" };
      }
      return { key: "processing", label: "Processing" };
    }
    if (st === "error") {
      return { key: "error", label: "Error" };
    }
    if (st === "cancelled" || st === "canceled") {
      return { key: "cancelled", label: "Cancelled" };
    }
    if (st === "completed" || st === "preview" || st === "rejected") {
      return { key: "ready", label: "Ready" };
    }
    return { key: "ready", label: "Ready" };
  }

  /**
   * Whether a cancellation outcome may own the RESPONSE panel.
   * Stale cancel for a previous id, or cancel while another turn is active, must not stick.
   */
  function shouldPresentCancellation(activeMqRequestId, canceledRequestId, queueHasWork) {
    const active =
      activeMqRequestId == null || activeMqRequestId === ""
        ? null
        : String(activeMqRequestId);
    const canceled =
      canceledRequestId == null || canceledRequestId === ""
        ? null
        : String(canceledRequestId);
    if (queueHasWork && active && canceled && active !== canceled) {
      return false;
    }
    if (active && canceled && active !== canceled) {
      return false;
    }
    return true;
  }

  /** Badge / status tone: cancel is amber, failure is red, active work is cyan. */
  function toneForSemantic(state) {
    const st = String(state || "").toLowerCase();
    if (st === "cancelled" || st === "canceled" || st === "cancelling" || st === "cancel") {
      return "cancel";
    }
    if (st === "error" || st === "failed" || st === "timeout") {
      return "err";
    }
    if (
      st === "completed" ||
      st === "success" ||
      st === "ready" ||
      st === "ok"
    ) {
      return "ok";
    }
    if (
      st === "processing" ||
      st === "speaking" ||
      st === "thinking" ||
      st === "generating" ||
      st === "synthesizing" ||
      st === "active"
    ) {
      return "active";
    }
    if (st === "preview" || st === "warn" || st === "rejected") {
      return "warn";
    }
    return "";
  }

  /**
   * Detect active-turn transition from Python queue snapshot.
   * Returns the new active id when it changed to a non-null value.
   */
  function activeTurnTransition(prevActiveId, nextActiveId) {
    const prev = prevActiveId == null || prevActiveId === "" ? null : String(prevActiveId);
    const next = nextActiveId == null || nextActiveId === "" ? null : String(nextActiveId);
    if (next && next !== prev) {
      return { changed: true, activeId: next };
    }
    if (!next && prev) {
      return { changed: true, activeId: null };
    }
    return { changed: false, activeId: prev };
  }

  /**
   * Whether S/N pending state should clear after a queue snapshot.
   * Pending clears when the active id is no longer the canceled target
   * (next turn visibly established, or idle).
   */
  function shouldClearSnPending(snInFlight, snPendingTargetId, activeMqRequestId) {
    if (!snInFlight) return false;
    const pending =
      snPendingTargetId == null || snPendingTargetId === ""
        ? null
        : String(snPendingTargetId);
    const active =
      activeMqRequestId == null || activeMqRequestId === ""
        ? null
        : String(activeMqRequestId);
    if (pending === null) return true;
    return active !== pending;
  }

  /**
   * S/N button label / disabled / hidden while a cancel is in flight.
   */
  function snControlState(snInFlight, canStopNext) {
    if (snInFlight) {
      return { disabled: true, hidden: false, label: "Stopping..." };
    }
    return {
      disabled: !canStopNext,
      hidden: !canStopNext,
      label: "S/N",
    };
  }

  global.VegaMqGuiSync = {
    shouldApplyMqOutcome: shouldApplyMqOutcome,
    statusAfterOutcome: statusAfterOutcome,
    activeTurnTransition: activeTurnTransition,
    shouldClearSnPending: shouldClearSnPending,
    snControlState: snControlState,
    shouldPresentCancellation: shouldPresentCancellation,
    toneForSemantic: toneForSemantic,
  };
})(typeof window !== "undefined" ? window : globalThis);
