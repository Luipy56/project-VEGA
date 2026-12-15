# RCA 0.0.127 — stuck Cancelled / red cancel semantics

## Symptom

After S/N on Alpha with Bravo queued: queue showed Running Bravo and mascot Speaking,
but RESPONSE stayed `Failed / Cancelled`. Cancel used the red error treatment.

## Root cause

1. GUI set RESPONSE via `setResponsePanel("failed", "Cancelled")` and badge tone `err`.
2. `statusAfterOutcome` returned Cancelled even when queue/speech work remained.
3. MQ cancel payloads may include `response_phase=failed`; GUI treated that as Failed.
4. Mascot `flash("error")` and outcome mapping folded cancelled into ERROR (red).

## Fix

- Amber `--cancel` token; `flash("cancel")`; Cancelled ≠ Failed.
- `statusAfterOutcome` prefers Processing/Speaking when work remains.
- `shouldPresentCancellation` blocks stale cancel ownership of RESPONSE.
- Cancel pulse priority below Speaking; tokens drive mascot colors when possible.
