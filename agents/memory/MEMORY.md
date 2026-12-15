# VEGA agent memory

## Product

- **VEGA**: macOS local assistant PoC (not a cloud chatbot).
- Decision model: **Ollaya** `laya:multilingual` at `http://127.0.0.1:11435`.
- Wake words: **VEGA** + **JARVIS** (`listen.wake.WAKE_WORDS`); whole-word strip; no ASR aliases (`pega`).
- Routing (FEAT 1302): internal controls → Laya tools (conservative) → Qwen default (`route_request`). Soft miss/negation → LLM, never tools. Manual Run: wake optional; Always Listening: wake required.
- Supported actions: chrome/terminal/finder open + new window (preview-only), volume up/down/mute.
- Reject labels: `unsupported_app`, `meta_or_negation`, `unknown` + lexical guards (Laya); top-level `unknown` is empty-only.

## Hard lessons

- Catalogue `examples` must be folded into Laya **criteria** (`decision._criteria_text`); bare examples fields are not sent by the API.
- `*_new_window` over-attracts; demote without new/another/ventana cue (`guards.remap_new_window_without_cue`).
- `score_temperature=0.7` sharpens probs for threshold `0.55` without changing argmax — not the same as weight fine-tuning.
- Do **not** fine-tune Laya ONNX via Modelfile examples; that does not update weights.
- UI vibrancy windows often fail `screencapture -l`; use opaque harness for screenshots.
- Never empty-loop commit stamp files (`time-of-last-review`) — fixed in upstream autoagents.

## Host

- Repo: `Luipy56/project-VEGA`, branch **`main`**.
- Machine: homemac (Apple Silicon), Ollaya + models local.
- Redmine: `#8564`.

## Phase 2 (partial)

- `context/` TemporalBuffer (FEAT 0001): RAM-only, opt-in default off, expire/clear/caps/segment_gap/dedupe. Not wired to listen/ yet.
- Settings privacy (FEAT 0004 / task 1401): opt-in toggle, retention minutes, clear-now, EN/ES room warning; disable clears buffer. Still no listen wire. **Tester 2026-12-11: PASS** → `CLOSED-0-20261211-1401-…` (44 unit + smoke).
- Retrieval (FEAT 0003 / task 1402): `context/retrieve.py` — `retrieve_near`, `retrieve_last_segments`, `retrieve_recent_cluster`, `format_for_prompt`; no LLM/embeddings. **Tester 2026-12-11: PASS** → `CLOSED-0-20261211-1402-…` (52 unit + smoke).
- Ollama client (FEAT 0005 / task 1403): `context/ollama_client.py` — loopback-only tags/chat/generate + `health_check`; config `ollama_*` under `[context]`; docs `docs/phase2_ollama.md`. Not wired to listen/.
- Listen buffer wire (FEAT 0002 / task 1404): `AlwaysListenManager` takes shared `TemporalBuffer`; records `final`/`endpoint` only when attached; opt-in via buffer `enabled`; wake/command path unchanged.
- Wake router (FEAT 0006 / task 1405): `context/router.py` — after Laya reject, EN/ES allowlist → `retrieve_recent_cluster` + Ollama; buffer text is untrusted data in prompt; tools never from buffer; refused when disabled/empty.
- E2E reminder (FEAT 0007 / task 1406): `tests/test_context_e2e.py` synthetic 10:20→10:31 path with mocked LLM; asserts hard_gap windowing (no full retention dump); manual checklist `docs/phase2_validation.md`. UI already shows `result_text` for `context_reminder`.
- Docs: `docs/phase2_temporal_context.md`. Phase 2A/2B FEAT queue drained through 1406.


## Sentinel 2026-12-11

- Filed watch `sentinel-vega-phase2-20261211`: 7 FEATs in `agents/tasks/hold/phase2/` (2A/2B). 2C deferred.
- Decision: Ollama-first for 2B; buffer opt-in default off; wire after finals in `listen/manager.py`.
- Blocker for AutoAgents drain: homemac keychain + gh token (ops).

- 2026-12-11 architecture review: keep hold; reorder 0004 before 0002; amend 0001 ACs (caps, thread-safe) before any promote. See `docs/phase2_sentinel_review.md`.

- 2026-12-11: Promoted FEAT-0001 only to agents/tasks/ (ready). 0002+ remain in hold/phase2. Dispatch blocked until homemac keychain unlock + gh auth login.

- 2026-12-11: Operator ordered full Phase 2 queue promote (0002–0007). Filenames 1401–1406 enforce order.


## Sentinel Phase 2C / VEMA 2026-12-11

- Watch sentinel-vega-phase2c-20261211: FEATs 2101-2106 (stub wiring).
- 2101–2105 CLOSED; 2106 e2e: `tests/test_vema_e2e.py` + `docs/vema_validation.md` (mocked Ollama → stub task id in UI).
- **Tester 2026-12-11: PASS** → `CLOSED-0-20261211-2106-vema-e2e` (5 e2e + 25 core + 45 VEMA regression + smoke).
- Model + live Maestro transport TBD (later FEAT; do not block stub validation).


## LLM candidate 2026-12-11

- Primary generative: Ollama `qwen3.5:9b` (Qwen 3.5 9B). Laya = tools only.
- VEMA 2101–2106 stub path CLOSED. Benchmark FEAT 2201 for homemac metrics.
- No live Maestro transport until VEMA protocol agreed.

## LLM Response Panel 2026-12-11

- FEAT 2201 CLOSED on disk (benchmark conditional yes; think=false). Archive commit may trail the agent-loop.
- FEAT 2301 (task `…-llm-response-panel`): VEGA Response panel implemented (`response_panel.py` + `ui_assets`); Qwen replies visible with lifecycle states; no chat/TTS/streaming.

## Laya intent router 2026-12-11 / binary 2026-12-12

- FEAT 2301 CLOSED locally (Response Panel, 0.0.36) then archived to main.
- FEAT 2401 implemented (v0.0.37): `context/intent_route.py` + general Qwen path; dataset `tests/eval_laya_routes.jsonl` (158) + heldout; offline eval `scripts/eval_laya_routes.py` (100% on labelled set); docs `docs/laya_intent_router.md`. Thresholds unchanged; VEMA separate.
- FEAT 2501 (v0.0.43): routes collapsed to `local_tool` / `llm` / `unknown`; wake path no longer branches context vs general; eval labels updated (100%).

## Wake gate hotfix 2026-12-11 (FEAT 2402)

- Operator: typed Run answered without VEGA (Hola → Qwen); context ask empty with AL off.
- Fix (then): ui.submit required extract_command wake; note_user_utterance for typed wakes.
- **Superseded 2026-12-12 (FEAT 1302):** Manual Run wake optional again (LLM-first); Always Listening still requires wake. `WAKE_WORDS=(vega,jarvis)`.

## LLM-first router + JARVIS 2026-12-12 (FEAT 1302)

- `route_request`: local_tool | llm (default) | unknown(empty only). No phrase allowlists.
- Soft Laya miss / negation / unsupported → Qwen, never tools. Eval 158/158 + heldout 32/32.
- Manual Run optional wake; AL wake gate unchanged. Docs `laya_intent_router.md`. v0.0.62.
- **Tester 2026-12-12: PASS** → `CLOSED-0-20261212-1302-router-llm-first-cleanup` (55+31 unit, eval 158/158+32/32, smoke) and `CLOSED-0-20261212-1302-wake-jarvis-central` (27 wake + 25 extended + rebuild + smoke; live mic optional).

## Sentinel LLM orchestration 2026-12-12

- Watch: sentinel-vega-llm-orch-20261212
- Docs: docs/phase2_llm_orchestration.md, docs/phase2_orch_sentinel_review.md
- Queued FEATs 2501–2506: binary Laya → hybrid retrieve → structured Qwen → ≤3 orchestrate → panel → e2e
- Scope: VEGA↔Laya↔Qwen only; VEMA out of scope
- Context default ON; typed ambient buffer + wake for tools/LLM (0.0.41+) remains
- FEAT 2501 UNTESTED (v0.0.43): binary Laya routes.
- FEAT 2502 (v0.0.44): `retrieve_hybrid_initial` + `[context]` min_fragments/target/max_initial; answer_context_query wired; 2504 will consume for loop.
- FEAT 2503 (v0.0.45): LLM response schema `complete`/`need_more_context`/`insufficient_context` + `chat_structured`.
- FEAT 2504 (v0.0.46): `orchestrate_llm_query` ≤3 structured calls + `retrieve_expand`; wake `llm` wired; FINAL ITERATION + safe fallback; no tools from orch.
- FEAT 2505 (v0.0.47): Response Panel orch phases (thinking/retrieving/finalizing) + Details `orch_*` diagnostics; progress poll API; intermediate drafts never shown; tools stay idle.
- FEAT 2506 (v0.0.48): orch e2e `tests/test_orch_e2e.py` + `docs/phase2_orchestration_validation.md` + optional `scripts/orch_live_metrics.py`.

## Structured context prompt 2026-12-12

- Amendment to orchestration: three layers (instructions / historical / current request).
- Explicitly reject already_sent_to_llm tracking.
- FEAT 2507 UNTESTED: `vega_llm_system_v1.txt`; selective pack (general skip ambient; recall hybrid; time near; follow-up prior turns); `clear_orchestration_conversation` on context clear; 2506 e2e covers amendment probes.

## VEGA identity 2026-12-12

- FEATs 2501–2507 CLOSED (binary Laya → orchestration → structured context).
- FEAT 2508 (v0.0.49): `load_trusted_system_prompt` assembles `identity`/`behavior`/`orchestration` + live capability facts; `orch_prompt_version=v2`; monolith v1 archived.

## Extended Voice Request 2026-12-12

- FEAT `…-0255-extended-voice-request` (v0.0.58→0.0.59): `classify_control` + `ActiveRequestBuffer`; start `VEGA, escucha esto` / `Escucha, VEGA` / `Escúchame, VEGA`; finish/cancel; capture UI; no Temporal dump during capture; short wake unchanged.
- Config `[extended_voice]`; Apple contextualStrings hints rebuilt.
- **v0.0.59:** wake-arm remainder start (`VEGA`→`escucha esto`/`escúchame`); `append_final(..., allow_error=True)` after limit; live mic checklist optional for 020 (offline gate).
- **Tester 2026-12-12: PASS** → `CLOSED-0-20261212-0255-extended-voice-request` (49+27+25 unit + smoke; live mic skipped optional).

## Animated mascot 2026-12-13

- FEAT `…-0402-animated-mascot-visual-states` (v0.0.71): procedural header canvas mascot (`ui_assets/mascot.js` + `mascot_state.py`); brand PNG kept; Appearance settings + developer preview; TTS Speaking deferred (`speaking_playback` hook). Docs `docs/mascot.md`. GitHub issue #0 placeholder — no gh comment.

## GUI 3.0 Liquid Minimal 2026-12-15

- FEAT `…-1138-gui-3-0-native-visual-refinement` at **0.0.115** (UNTESTED): Companion mascot-only + native drag; Interaction Liquid Minimal (centered title, quiet composer, circular Run); Idle glow off; opaque shot harness `scripts/gui30_validation_shots.py` → `docs/gui-3.0/validation/`. Vibrancy windows still prefer opaque harness for `screencapture`.

