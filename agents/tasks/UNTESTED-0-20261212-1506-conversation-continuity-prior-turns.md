# UNTESTED-0-20261212-1506-conversation-continuity-prior-turns

## Meta
- **Status:** untested (implementation landed with Sentinel; mic/live Qwen pending)
- **Priority:** P0
- **Host:** homemac

## What's wrong / Why
Real logs (PID 29024, 14:55–15:00): most `orch.pack` events had
`want_history=false` / `selection_mode=none` / `fragment_count=0`, so arbitrary
follow-ups lost prior VEGA answers. Root cause: `include_prior_turns` was gated
by `_FOLLOWUP_PHRASES` when ambient history was skipped.

## One-sentence diff
Always inject the newest N completed VEGA turns into LLM packs; keep ambient
selection selective and phrase-free for conversation continuity.

## Acceptance Criteria
- [x] Arbitrary follow-up without phrase list includes PRIOR VEGA TURN
- [x] Independent knowledge ask skips ambient dump but may keep prior turns
- [x] Ambient recall path still packs TemporalBuffer when cues match
- [x] orch.pack logs prior/buffer counts
- [ ] Live mic + Qwen 3.5 9B scenarios A–G from continuity brief
