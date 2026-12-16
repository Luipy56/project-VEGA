# Human UAT regression scenarios (phase1-20261216-230423)

Preserve these as regression checks for Core Experimental vs legacy harness.

| Finding | Legacy observation | Core Experimental expectation |
| --- | --- | --- |
| Favorite number forgotten after repeated compactions | 4 compactions / 34 turns; fact lost | Plain-content Core compaction; fewer / bounded drops; ops IDs outside chat |
| Language-policy retries | 13.7s / 15.4s retries | **None** (no language-retry inference) |
| Docker audio delay | 22.3s before audio | Ref B path; log synth/play timings per fragment |
| Preview OFF allowed Mac telemetry | Legacy Mac preflight | Ops only when host `execute_allowed` (Preview/Execute) is true |
| Excessive follow-up questions | Prompt behaviour | Core system prompt discourages unsolicited questions |
| Display-only / silent unavailable | Always spoke | `{}` / display-only supported by schema |
| Voice identity change | Fallback to other voice | `VEGA_TTS_REF_B_STRICT=1`: retry Ref B once, then display + error (no silent Apple say) |
| 418-char single TTS chunk | One synthesis | Sentence-aware segments ~150–200 chars, short first fragment |

Run id reference: `phase1-20261216-230423` (v0.0.127 / pydantic_ai / legacy — **not** Core).
