# Phase 2 — Validation checklist (Temporal Context)

Short manual + automated gates for the “what was I saying?” reminder path
(FEAT 0007 / task `1406`). Preserve Always Listening (Phase 1); do not treat
this as a license to change wake matching.

## Automated (required)

```bash
cd ~/Repos/project-VEGA
.venv/bin/python -m unittest tests.test_context_e2e -q
.venv/bin/python -m unittest \
  tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order -q
./scripts/smoke_ui_launch.sh
```

Optional catalogue sanity (Phase 1):

```bash
.venv/bin/python main.py --evaluate tests/eval_heldout.jsonl
```

**PASS rules for `tests.test_context_e2e`:**

- Synthetic 10:20 / 10:30 / 10:31 timeline yields a mocked LLM reminder.
- Prompt / `prompt_context` contains the 10:30–10:31 neighborhood only.
- 10:20 (and other pre–`hard_gap`) talk is **absent** from the prompt even when
  still inside the 30-minute retention window.
- **FAIL** if the full retained buffer is dumped into the user prompt without
  retrieval windowing.

## Manual (optional live Ollama)

Prereqs: Always Listening working; Ollama on `127.0.0.1:11434` with the
configured model (see `docs/phase2_ollama.md`); Settings → temporal context
**enabled**.

1. Enable context in Settings (opt-in). Confirm room / privacy copy is visible.
2. Speak ~1–2 minutes of filler that should age past `hard_gap_seconds` (default 120s), **or** wait after earlier chatter.
3. Speak a short coherent explanation (the “important” cluster).
4. Pause; say something like “I've lost my train of thought.”
5. Wake: **“VEGA, what was I saying?”** (or ES: **“VEGA, qué estaba diciendo?”**).
6. Result panel shows a short reminder (`Completed` / Context reminder) — **not** a tool Preview, **not** the entire half-hour transcript.
7. Disable context in Settings → buffer clears; repeating the wake phrase should Reject with a clear disabled / empty reason.
8. Tool sanity: **“VEGA, abre Chrome”** still Preview/Executes on the Laya path (no Ollama reminder).

TTS of the reminder is **out of scope**.

## Out of scope / do not block on

- Maestro 2C handoff
- Embeddings / disk persistence / cloud LLM
- Changing wake-word rules
