---
## Closing summary (TOP)

- Hotfix: wake gate on typed Run, typed buffer notes, context paraphrases, System panel for empty buffer.
- Closed with 2401 archive.
---

# FEAT-0-20261211-2402-wake-gate-typed-buffer

## Meta
- **Status:** `closed` (hotfix landed)
- **Priority:** P0 — operator rejection of FEAT 2401 manual UX
- **Depends on:** FEAT 2401
- **Source:** Operator report 2026-12-11 — answered without VEGA; context ask empty

## One-sentence diff
Require VEGA on typed Run, record typed wakes into the temporal buffer, and fix context paraphrases / empty-buffer panel labeling.

## Acceptance Criteria
- [x] "Hola" / "si lees esto di 3030" without VEGA → Rejected, no Qwen call
- [x] "VEGA, si lees esto di 3030" → Qwen reply visible
- [x] Prior typed VEGA lines fill buffer when Temporal Context on; "VEGA, de qué estábamos hablando?" can remind
- [x] Empty buffer message is System status, not Qwen Failed
- [x] Existing offline unit tests still green
