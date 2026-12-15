/**
 * VEGA 0.0.126 — MQ active-turn sync + S/N idempotent cancel helpers.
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
    if (st === "error" || st === "cancelled" || st === "canceled") {
      return { key: st === "canceled" ? "cancelled" : st, label: st === "canceled" ? "Cancelled" : state };
    }
    if (queueHasWork || speakingOrSynth) {
      if (speakingOrSynth) {
        return { key: "speaking", label: "Speaking" };
      }
      return { key: "processing", label: "Processing" };
    }
    if (st === "completed" || st === "preview" || st === "rejected") {
      return { key: "ready", label: "Ready" };
    }
    return { key: "ready", label: "Ready" };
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
  };
})(typeof window !== "undefined" ? window : globalThis);
