# Phase 2A.1 — TTS reliability + memory diagnostics

Branch: `vega/v1-phase1-memory` (no merge / deploy).
UAT reference: `phase1-20261216-185620`.

## Root causes

### 1. Cross-turn TTS dedupe → `silent_no_audio`

`SpeechQueue._seen` survived across `configure_turn()` epochs. Identical finals
(hashes `36914228…`, `2ec5c67a…`) were rejected on later turns →
`chunks_enqueued_for_epoch == 0` → drain `silent_no_audio`.

**Fix:** clear `_seen` when the SpeechQueue epoch changes. Intra-turn dedupe kept.
Log `tts.enqueue_rejected` / UAT diag with reason `duplicate_in_turn`.

### 2. Premature MQ completion

`mark_speech_turn_complete()` could resolve the drain Future whenever the queue
looked empty, racing the worker `popleft` → synthesize/play window. MQ logged
`speech_finished` / `turn_completed` while synthesis/playback still ran; listening
released early.

**Fix:**
- Claim `_speaking` + `synthesizing` under the same lock as `popleft`.
- `mark_speech_turn_complete` only resolves drain for *truly silent* turns
  (`chunks == 0` and not busy). Chunked turns drain only from the worker after
  synth + playback.

### 3. Compaction audit (no policy change)

`_estimate_tokens` uses `json.dumps([str(m)…])`. Pydantic message `str()` carries
repr/metadata → ~10× char inflation vs plain part text in a 26-message short
dialog sample (`compaction_audit.json`). Real UAT also carried ambient/tools, so
`compact_high` can fire early. Helper `audit_token_estimate()` added for
diagnostics only.

### 4. Opt-in UAT diagnostics

`VEGA_UAT_DIAG=1` → `uat_diagnostics.jsonl` under the log day dir.
Captures effective post-hook model messages (summaries), TTS reject/drain, backend
name. No credentials. Off by default.

## Tests

`tests/test_phase2a1_tts_mq.py` (barrier fake backends, no sleep-as-sync) +
`tests.test_message_queue_124` — OK.

## Preserve

No prompt/model/memory-policy/GUI/deps changes. Reference B unchanged.
