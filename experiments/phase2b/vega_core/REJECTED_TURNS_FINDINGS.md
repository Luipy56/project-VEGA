# Rejected turns investigation — core-exp-20261217-011413

## Summary

| Metric | Value |
| --- | --- |
| Turns with `state=Rejected` and `result_len=10` | 6+ (ui.jsonl) |
| Rejection reason string | `empty_turn` (exactly 10 characters) |
| Root cause | Valid silent model JSON `{}` was treated as failure because `if not last_validated` is true for `{}` |

## Per failed core_diag (ok=False)

| Diag | User | Raw model path | Validation | Orchestrator reason | Intended? |
| --- | --- | --- | --- | --- | --- |
| turn-01cc9d9969 | Oye no digas nada | inferred `{}` / silent | would be valid silent | `empty_turn` → Rejected | **Yes, silent** — wrongly rejected |
| turn-037e436679 / 609ce2a2f2 / a9f1ff60c2 | Bien hecho | silent `{}` | valid silent | `empty_turn` | Likely silent ack — wrongly rejected |
| turn-8c1e3d7ec6 / 9ee031b8d1 | OK | silent `{}` | valid silent | `empty_turn` | Likely silent — wrongly rejected |
| turn-df67f287cd / e2837edcac / e748456484 | apaga el PC | silent or no action (Preview) | silent / deny | `empty_turn` | Unexpected silence vs deny message |

Diag files before the fix did **not** store `validation_error` / raw JSON (now added).

## Schema

`{}` is valid (all fields optional). `silent=True` is intended. Fix: track `got_validated` so empty object is Completedsilent, not Rejected.

## Spanish / missing speech (operator note)

- Model sometimes returned Spanish in `speech` (e.g. `Hola, señor.`, night definition) while policy is English.
- Night turn had **English `display`** + **Spanish `speech`**; TTS used Spanish → Ref B / EN path risk → audible gaps.
- Fix: prefer English `display` for TTS when `speech` looks non-English.
- `vega_core.tts_fragment` logged `backend=none` because it read `last_path` at enqueue time (before synthesis). Now logs `vega_core.tts_backend_effective` after drain.

## Phase 2B.1.2 correctness checklist

| Item | Status |
| --- | --- |
| `execute_allowed` default false | Yes (2B.1.1) |
| Response-only follow-up | Yes |
| No double dispatch | Yes |
| Denied “Done.” not published | Yes |
| Cancel before publish/commit | Yes |
| Ollama top-level `think=false` | Yes |
| Unconditional `or True` test | **Removed in this patch** |
