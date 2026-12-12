# Phase 2 — Orchestration validation (FEAT 2506)

Automated + optional live gates for the VEGA ↔ Laya ↔ Qwen orchestration stack
(binary Laya → selective context → ≤3 structured Qwen calls → Response Panel).
Preserve Always Listening and tool-first Laya routing. **No VEMA.**

See also: `docs/phase2_llm_orchestration.md`, `docs/phase2_ollama.md`.

## Automated (required)

```bash
cd ~/Repos/project-VEGA
.venv/bin/python -m unittest tests.test_orch_e2e -q
.venv/bin/python -m unittest tests.test_orchestrate tests.test_context_e2e -q
.venv/bin/python -m unittest \
  tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order -q
./scripts/smoke_ui_launch.sh
```

Optional route catalogue sanity:

```bash
.venv/bin/python scripts/eval_laya_routes.py
```

**PASS rules for `tests.test_orch_e2e` (mocked Ollama only):**

| Probe | Expect |
|-------|--------|
| Tool regression | Accepted `chrome_open` → `local_tool` Preview; no `chat_structured` |
| Negation | `don't open Chrome` → `llm` (Completed); no tools; Qwen answers without execution |
| General LLM | Ambient transcript **not** packed; `CURRENT_REQUEST` present |
| Contextual recall | Hybrid window includes recent talk; pre–`hard_gap` noise absent |
| Short initial / boundaries | Hybrid pack ≤ `max_chars`; min fragments honored |
| Expansion | `need_more_context` → second call can complete |
| Max iterations | Always `need_more` → ≤3 calls + FINAL ITERATION + safe fallback |
| Empty buffer | No invented UNTRUSTED block |
| Follow-up | Prior VEGA answer in history; ambient omitted |
| Injection | Toolish / prompt-injection text fenced as DATA only; no `tools.dispatch` |
| No request duplication | Current ask appears once under `CURRENT_REQUEST` |
| Fragment reuse | Same ambient fragment may appear on later separate asks (no `already_sent`) |
| Mixed ES/EN | General ES skips ambient; EN recall windows correctly |

**FAIL if** the full retention buffer is dumped into a recall prompt, or if
orchestration dispatches macOS tools.

## Live metrics (optional — homemac)

Prereqs: Ollama on loopback with the configured model (`docs/phase2_ollama.md`);
do **not** invent latency or token targets.

```bash
.venv/bin/python scripts/orch_live_metrics.py
.venv/bin/python scripts/orch_live_metrics.py --out docs/_orch_live_raw.json
```

The script prints and optionally writes measured:

- wall latency per fixture (ms)
- prompt / completion token counts when Ollama returns them
- first-pass `complete` rate (share of fixtures that finish in 1 structured call)
- estimated chars/token vs `DEFAULT_ESTIMATED_CHARS_PER_TOKEN` (document ratio; do not tune inventively)

**Report path:** paste numbers into the task Testing notes or a short Redmine /
GitHub comment. If Ollama is down, the script exits non-zero and writes no
fabricated metrics.

## Manual (optional)

1. Settings → Temporal Context **on**.
2. Speak / type ambient lines, then wake: **“VEGA, what was I saying?”** → panel answer, not a tool Preview.
3. Wake: **“VEGA, explain transformers”** → general answer; Details show orch diagnostics without dumping buffer text.
4. Wake: **“VEGA, don't open Chrome”** → Response Panel via Qwen (no tool execution).
5. Wake: **“VEGA, open Chrome”** → Preview / Execute on Laya path.
6. Disable Temporal Context → recall wakes fail closed with a clear reason.

## Out of scope / do not block on

- Live Maestro / VEMA transport
- TTS or streaming chat history
- Inventing latency/token SLOs without homemac measurements
- Changing wake-word rules or Laya confidence thresholds
