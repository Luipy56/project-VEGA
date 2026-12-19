# Changelog

## 0.0.138

- Liquid Glass light interface for the main window, Settings, Companion, and Initialization.
- Message Queue publishes the validated response before TTS drain. Speech continues asynchronously.
- Chat model selector lists installed Ollama models. Apply model loads and verifies before persist. Cancel does not change the active model.
- Startup view shows real Laya, Qwen, Qwen3-TTS, Reference B, and Speech states. Welcome speech runs once when required components are ready.
- Diagnostics indicator is discreet. Core architecture, prompt contract, memory semantics, Laya routing, Message Queue guarantees, Always Listening, Reference B, and VEMA protections stay in place.


## 0.0.137

- VEGA Core is the default brain. The standard launcher is `./run.sh`.
- Core runtime moved from experiments to `context/vega_core`, with the editable prompt and JSON schemas.
- No silent fallback to legacy orchestration. Live Maestro stays disabled.
- Diagnostics and transcripts stay off unless `VEGA_CORE_DIAG=1` or `VEGA_LOG_TRANSCRIPTS=1`.
- `system_status` sends a compact valid snapshot with human-readable units. JSON is not sliced.
- The response-only round keeps the original user request.
- Reference B strict voice, Laya, Message Queue, listening protection, and VEMA 0.0.128-0.0.131 protections stay in place.


## Core experimental line (fork labels 0.0.128-fork to 0.0.136-fork)

These notes belong to the accepted Core baseline. The fork patch numbers
overlap the canonical 0.0.128 to 0.0.131 security releases below.

## 0.0.134-fork

- Phase 2B.4: non-wake speech stays in ambient memory. Wake commands and typed input stay in conversation history only.
- Operational failures stay in diagnostics. Conversation history stores the delivered assistant text.
- Experimental system prompt replaced with the simplified editable resource.

## 0.0.133-fork

- Phase 2B.3: development diagnostics stay on VEGA_CORE_DIAG, with a visible Diagnostics ON indicator in the experimental launcher.
- Conversation logs record ambient, STT, typed, wake, request, Laya, speech, display, silent, rejected, and canceled events.
- core_diag stores full per-turn prompt, history, raw model JSON, authorization, TTS fragments, and provider timings when reported.
- TTS prepare/play now records the actual backend. Run export writes one ZIP per run_id.

## 0.0.132-fork

- Silent Core turns now release the MQ speech wait so the GUI does not stay on Processing.
- Greetings and questions must get a short English reply; `{}` stays reserved for explicit silence.

## 0.0.131-fork

- Detect short Spanish replies such as "Hola. Estoy bien." and keep English user-facing output.
- Settings chat/sanitize model controls are selects filled from Ollama `/api/tags`.
- Details shows the active Chat model.

## 0.0.130-fork

- Strict speech/display routing: missing `speech` means no TTS; display-only stays silent.
- TTS segments: 180 soft target, complete sentences up to 220 stay intact, residual fragments rebalanced.

## 0.0.129-fork

- Fix startup crash: export `update_generative_model_toml` from `context` so the GUI can import Settings.

## 0.0.128-fork


- Experimental worktree version label: GUI title / Settings show `v0.0.128-fork` so this build is distinct from installed `v0.0.118`.
- Patch bump policy: every material update increments patch; `-fork` suffix is kept.
## Canonical security line

## 0.0.130

- AuthorizedMaestroEgress: sole outbound Maestro work boundary (fail closed; no unsafe bypass flag).
- Preview cannot remote-work; confirmed resume sends prefer=resume / resume_only.
- Legacy answer_vema_query and orchestrate routed through the same gate.
- Host English VEMA speech via SpeechScheduler / Qwen3-TTS; stale MQ speech drain addressed at speak time.
- Faithful operator prompt forwarding for delegation.

0.0.129

- VEMA confirmation contract: no legacy unsafe `maestro_work` when `safe_session_continuity` is off.
- Model `session_ref` / `force_create` removed from the effective work tool path; Python owns routing.
- Read-only resolve → confirm → execute; host English speakable text for confirm/ack.
- Faithful operator prompt forwarding; `need_confirm` does not mark the turn as delegated.
- Expose effective `safe_session_continuity` in VEMA settings (runtime merge).


## 0.0.128

- Safe VEMA session continuity (feature flag `safe_session_continuity`, default **off**).
- Persistent user-confirmed `SessionBindingStore`; MRU cache is not a binding.
- Model `session_ref` and `force_create` are untrusted and ignored when the flag is on.
- Strict resolve → user confirmation → execute (read-only resolve; no work side effects).
- Maestro keeps `[source:vema]` from authenticated gateway context; no duplicate SessionStore.

## 0.0.127

- Cancellation visual lifecycle: after S/N, next active turn owns RESPONSE (no stuck Failed/Cancelled).
- Color semantics: orange/amber = intentional Cancelled; red = Failed/error; cyan = Processing/Speaking; green = Ready.
- Mascot amber cancel pulse (~600 ms); Speaking outranks cancel; design tokens via `--cancel` / `--active`.
- Cancelled is not Failed. MQ/SpeechQueue/TTS unchanged.


## 0.0.126

- S/N (formerly STOP/NEXT) targets the displayed active `mq_request_id`.
- Repeat clicks for an already-canceled id are idempotent (do not cancel the next turn).
- Immediate `Stopping...` feedback; control stays disabled until the next active request appears in the Python queue snapshot.
- Instrument click → handler → cancel → audio terminate → GUI ack timestamps; report click-to-cancel latency.
- No fixed sleeps in cancellation; FIFO / per-epoch drain / Reference B / GUI 3.0 preserved.


## 0.0.125

- GUI RESPONSE/status/mascot bind to the active Message Queue request id.
- On dispatch, clear prior turn presentation and show Processing for the new active turn.
- Ignore stale MQ outcome callbacks from previous request ids (screenshot: Charlie running, Bravo Completed).
- Do not show Ready while queue work or TTS playback remains.
- No changes to MQ FIFO scheduling or SpeechQueue drain / Qwen3-TTS.

## 0.0.124

- P0: Message Queue waited with bare `tts_enabled()` (no config) -> always `skipped` while TTS still played.
- SpeechQueue now exposes per-epoch drain Futures; MQ waits on `wait_turn_drain` after passing app `prompt_config`.
- `speech_finished=skipped` is invalid for enabled TTS; silent turns use explicit reasons (`silent_tts_disabled`, `silent_no_audio`).
- Regression: 5s fake FIFO with timestamps; real Qwen3 timing verify proves drain before next dispatch.
- Opt-in `VEGA_MQ_TEXT_TRACE=1` logs input/output text by request id (local only).

## 0.0.123

- Fix Message Queue speech wait: do not advance until playback/synth drains (not on speech_turn_complete alone).
- Root cause of missing audio in 0.0.122 acceptance: next turn bumped SpeechQueue epoch and stale-dropped prior chunks.
- Atomic busy handoff so GUI never sees idle while pending remains; stable Remove rows from Python snapshot.
- Lifecycle logs: enqueued/dispatched/execution_*/speech_*/turn_completed|canceled.
- Deterministic tests A-D; real Qwen3-TTS five-playback FIFO verify.

## 0.0.122

- Add application-level Message Queue for complete assistant turns (FIFO; one active until process + speech done).
- RUN enqueues without interrupting; STOP/NEXT cancels active turn/speech and advances.
- Freeze Preview/Execute at enqueue; bounded pending with visible rejection; GUI queue strip.
- Deterministic FakeSpeech MQ tests (16 scenarios); headless verify script.

## 0.0.121

- Add real Qwen3-TTS smoke (`excerpt_01b_v1` / 1.7B Base 8-bit); fail on Apple say / RVC / FakeSpeech.
- Root cause: `VEGA_TEST_MODE=1` (set by `tests/__init__.py`) skips `config.local.toml`, so unit runs kept TTS on with Qwen3 off and fell through to macOS `say`.
- Keep unit Mac-tool tests silent (TTS off); FakeSpeech remains for fast tests.

## 0.0.120

- Report physical RAM from `sysctl hw.memsize`; never treat free/available as total.
- Block Laya local actions on Mac status/health questions (e.g. overheat not volume_up).
- Label process rankings as CPU-sorted with exact host process names.

## 0.0.119

- Speak Mac telemetry answers on the sync/preflight path (SpeechScheduler).
- Strip parroted identity/TTS-contract prose so Aqua and speech share one answer.
- Broaden process-tool host routing; tighten concise Mac telemetry prompts.
- Startup UX: mascot Processing + Preparing systems... with engine details secondary.

All notable changes to Project VEGA are documented here.

## [Unreleased]

## [0.0.118] — 2026-12-15

### Fixed
- Mac Awareness tools now run via host preflight (streaming Qwen often said it would check with tool_calls=0).
- Prefer sync orchestration for telemetry asks; keep stream for ordinary chat.
- Tool lifecycle logs: offered / selected / started / completed / errors.

### Added
- Config-driven model startup warmup (Laya, Qwen3.5 keep_alive, Qwen3-TTS Reference B) with Aqua readiness banner + retry.
- Spoken Mac-answer discipline (one or two factual English sentences from measured values).

### Notes
- Rollback: tag `v0.0.117` / `project-VEGA-release-0.0.117` / app backup.
- No Message Queue, MAVE, clipboard, or arbitrary shell execution.

## [0.0.117] — 2026-12-15

### Changed
- Action-intent routing safety: conversational / hypothetical talk about Terminal (and other local actions) no longer executes Laya tools; explicit imperatives still do.
- Mac Awareness v1: read-only `mac_system_status` / `mac_list_processes` tools with structured metrics (source, unit, timestamp, unavailable).
- Capability registry tool `list_vega_capabilities` (single source of truth; not duplicated in the system prompt).

### Notes
- No arbitrary shell execution, MAVE, clipboard, or Unified Message Queue.
- Rollback: tag `v0.0.116` / `project-VEGA-release-0.0.116` / app backup.

## [0.0.116] — 2026-12-15

### Changed
- Merge `wt/corrective-107-ux` (speech / TTS / progressive tool acks through 0.0.113) into `main` with GUI 3.0 Liquid Minimal (0.0.114-0.0.115). Single canonical line going forward.

### Notes
- Live app should run from this tree / a fresh 0.0.116 release dump, not the old 0.0.113 dump alone.

## [0.0.115] — 2026-12-15

### Changed
- GUI 3.0 Liquid Minimal polish: centered restrained title, quieter single-surface composer, circular Run control, denser Settings material; expand control hard-hidden from a11y traversal.
- Opaque Aqua validation capture harness (`scripts/gui30_validation_shots.py`) writes Interaction / Companion / Settings shots under `docs/gui-3.0/validation/`.

## [0.0.114] — 2026-12-15

### Added
- Mascot organic gaze: saccade + fixation, asymmetric blink, weighted behavior scheduler, soft interrupt; developer preview gaze buttons; `tests/test_mascot_gaze.py`.
- GUI 3.0 Liquid Minimal Interaction layout: hero mascot + Ready row, composer with integrated Run arrow, compact Companion/Settings toolbar, quieter response hierarchy, shared design tokens/docs under `docs/gui-3.0/`.
- Companion Mode docs and presentation tests (`docs/companion-mode.md`, `tests/test_ui_presentation.py`).

### Changed
- Companion compact layout uses an explicit mascot size slot (no CSS scale); native AppKit background/mascot drag; settled companion is mascot-only (expand via tap / Esc / ⌘⇧E / menu).
- Idle ring permanent glow reduced; Speaking/Listening/Thinking glow unchanged.

### Fixed
- TOML `[ui]` prefs writer repairs glued section headers and merges duplicate `[ui]` blocks before patching.

## [0.0.113] — 2026-12-15

### Changed
- Progressive tool interventions: after a verified long-running tool start, speak one generic English acknowledgment (`I'll check that, sir.`) with no extra LLM call.
- Fast tools (complete before `min_tool_ack_ms`) discard the pending acknowledgment before playback.
- Pending acknowledgments yield to final/fragment speech so audio never stacks.

### Notes
- Rollback: tag `v0.0.112` / backup of installed app.
- No Qwen3-TTS weight, reference, or synthesis parameter changes.

## [0.0.112] — 2026-12-15

### Fixed
- UnboundLocalError on `log_event` inside pydantic orchestration (local import shadowed the module binding and broke turns).

### Notes
- Rollback: tag `v0.0.111` / `project-VEGA-release-0.0.111`.

## [0.0.111] — 2026-12-15

### Fixed
- Microphone recognition no longer stays blocked after TTS when Compact Mode (or any path) restarts the Apple Speech listener and reuses low session ids.
- ListeningGate clears sticky session contamination on listener enable; post-playback echo filtering for the speaking turn is preserved.
- Drop diagnostics now report turn/release/ceiling state without capturing microphone audio.

### Notes
- Rollback: tag `v0.0.110` / `project-VEGA-release-0.0.110`.
- No Qwen3-TTS weight, reference, or synthesis parameter changes.

## [0.0.110] — 2026-12-15

### Fixed
- Progressive speech no longer duplicates when final markup cleanup arrives: keep the stream plan and speak only the unspoken suffix.
- Stale-epoch chunks synthesized during cancel are dropped before playback.
- ListeningGate no longer ends on scheduler_complete while synthesis is still pending; internal cancel can keep the gate open.

### Notes
- Rollback: tag `v0.0.109` / `project-VEGA-release-0.0.109`.
- No Qwen3-TTS weight, reference, or synthesis parameter changes.

## [0.0.109] — 2026-12-15

### Fixed
- Real-app release dump now carries `config.local.toml` so Qwen3-TTS / Reference B stays enabled.
- 0.0.108 fell back to Apple `say` because gitignored local TTS prefs were omitted from `project-VEGA-release-0.0.108`.

### Notes
- Rollback: tag `v0.0.108` / `project-VEGA-release-0.0.108`, or `v0.0.106`.
- Do not rely on Preview for voice acceptance.

## [0.0.108] — 2026-12-15

### Changed
- Promote corrective conversational UX line to real macOS app (leave Preview channel).
- English-only spoken-first contract, literal `Say` routing, numeric digit readback.
- Qwen3.5 thinking separated via native Ollama `think=false` + structural tag FSM.
- Speech completeness: cross-pop phrase hold, forced final remainder, soft budget headroom.
- Language-policy retry is tool-less and side-effect safe; no canned English replace.

### Notes
- Continues from 0.0.107 Preview corrective work (`wt/corrective-107-ux`).
- Stable marker for previous release: git tag `v0.0.106`.

## [0.0.107] — 2026-12-15 (Preview corrective)

- Conversational UX Preview line: English-only spoken-first replies, contextual acks, TTS utterance sanitize, opt-in TTS debug traces, mascot synthesizing state.

## [0.0.106] — 2026-12-14

### Added
- Stable consolidation candidate: Companion/mascot WIP + Qwen3-TTS Aqua adapter + RVC Prosody B fallback.
- `update_tts_qwen3_toml` / `update_tts_rvc_toml` helpers for local enablement.

### Notes
- Shared defaults keep `[tts_qwen3]` / `[tts_rvc]` disabled; enable via `config.local.toml` (gitignored).
- Branch `wt/stable-consolidate-106` only — do not promote to main / VEGA.app until Phase 3.
- Prosody C not included.

## [0.0.105] — 2026-12-14

### Added
- Experimental English-only native Qwen3-TTS 1.7B Base 8-bit adapter (`context/tts_qwen3.py`), opt-in via `[tts_qwen3]` / `VEGA_TTS_QWEN3`.
- Warm MLX worker (`scripts/qwen3_tts_warm_worker.py`) with configurable idle unload; SpeechScheduler selects Qwen3 > RVC > say.
- EN failure falls back once to DOOM RVC Voice A + Prosody B (then say); never double-plays. Spanish stays native `say`.
- Automated accept: `scripts/accept_aqua_qwen3_105.py`; docs `docs/tts_qwen3_105.md`.

### Notes
- Disabled by default. Uses approved `excerpt_01` reference only (`excerpt_03` rejected).
- No Prosody C segmentation. Sentence streaming remains SpeechQueue / speech_safe.
- Branch `wt/qwen3tts-aqua-105` only — do not merge into dirty main / installed VEGA.app until human Aqua listen.

## [0.0.104] — 2026-12-14

### Changed
- English DOOM RVC uses Prosody B speaking rate (`[tts_rvc] say_rate_en = 160`) whenever RVC is enabled.
- No C-style artificial clause segmentation or inserted pauses.

### Notes
- Voice A RVC params unchanged (`index_rate=0.5`, `protect=0.5`, `filter_radius=3`).
- Spanish stays native macOS `say` (scheduler rate / system default).
- RVC remains opt-in (`[tts_rvc] enabled` / `VEGA_TTS_RVC`).


## [0.0.103] — 2026-12-14

### Fixed
- Speech language detect: punctuation no longer breaks Spanish markers (`Hola.` → native say, not RVC).
- Aqua launch on clean HEAD: export minimal `update_ui_toml` (Companion prefs writer was only in dirty main WIP).

### Added
- Experimental English-only DOOM VEGA RVC TTS adapter (`context/tts_rvc.py`), opt-in via `[tts_rvc]` / `VEGA_TTS_RVC`.
- SpeechScheduler uses `make_tts_backend` (RVC off by default; Spanish stays native `say`).
- Warm single-engine holder; convert/play on SpeechQueue worker (not Aqua UI thread).
- Scripts: `scripts/bench_rvc_qwen.py`, `scripts/gen_en_tuning_samples.py`; docs `docs/tts_rvc_103.md`.

### Notes
- Default TTS remains macOS `say`. RVC failure falls back once (no duplicated audio).
- Branch `wt/rvc-0.0.103` only — do not merge into a dirty main GUI checkout until verified.
- Reuses Voice Lab cache/model/MLX; no new training.

## [0.0.102] — 2026-12-14

### Fixed
- Companion Mode polish: hide brand/title chip and titlebar strip; larger 220×220 face; expand control kept.

## [0.0.101] — 2026-12-14

### Fixed
- Companion Mode larger (200×200) so the mascot is not clipped; added an expand button and tap-to-expand (WKWebView dblclick was unreliable).

## [0.0.100] — 2026-12-14

### Fixed
- Companion collapse: run NSWindow chrome/shadow/setFrame on the Cocoa main thread (fixes AppKit EXC_BREAKPOINT when pressing compact).

## [0.0.99] — 2026-12-14

### Fixed
- `config_io._set_in_section` no longer glues new keys onto a non-empty `[ui]` header (`[ui]key = …`); recovers glued headers and merges duplicate `[ui]` blocks before patching.
- Restored parseable `config.toml` `[ui]` after companion prefs write corruption (unblocked `load_config` / `test_core` / smoke).

## [0.0.98] — 2026-12-14

### Added
- Interaction ↔ Companion presentation modes on the same pywebview/`NSWindow` (~480 ms native frame morph).
- Companion: mascot-only compact window (~128×128), ~130% mascot scale, drag, double-click / menu / keyboard expand.
- Optional Always on Top (default off) + persisted mode/positions in `[ui]`.
- Docs: `docs/companion-mode.md`; tests: `tests/test_ui_presentation.py`.

### Fixed
- `update_*_toml` empty-section insert no longer glues `key = value` onto the `[section]` header line.

### Notes
- Dev animation lab / slow-mo knobs remain out of scope.
- Operator visual QA on Aqua still required for morph feel.

## [0.0.97] — 2026-12-14

### Added
- Experimental Voice Lab: offline DOOM VEGA RVC v2 (MLX) conversion PoC (`voice_lab/`).
- Provenance + measured REPORT under `voice_lab/docs/` (weights stay in `~/Library/Caches/vega-voice-lab/`).
- `[tts_rvc] enabled = false` config stub. Default TTS remains macOS `say`.

### Notes
- Warm RVC-only short infer ~0.36s; with `qwen3.5:9b` resident ~1.77s.
- Concurrent Qwen tok/s drop ~8% in the measured run.
- Recommendation: keep experimental; do not promote to default production TTS yet.
- Human speaker listen still required for timbre/intelligibility (especially Spanish).

## [0.0.96] — 2026-12-14

### Changed
- Wire live TTS playback to the header mascot Speaking state (`get_tts_playback` → `speaking_playback`).

## [0.0.95] — 2026-12-14

### Fixed
- Self-listening protection is turn-scoped: the gate no longer releases on transient TTS queue-idle between sentence fragments.
- Delayed Apple Speech finals after TTS ends are dropped via contaminated `session_id` ceiling, not by lengthening the resume delay alone.
- One recognition flush (`stop`/`start` on the Apple helper) runs once at the end of the complete TTS turn.

### Notes
- Root cause of 0.0.94 speaker failure: gate released ~400 ms after `say` exit while Apple silence finals often arrive ~1 s later with wake words from VEGA's own speech.
- Human Aqua speaker acceptance remains pending. TTS stays off by default.
- Not AEC. No voice barge-in while speaking.

## [0.0.94] — 2026-12-14

### Added
- Half-duplex self-listening protection: while TTS plays, Always Listening drops partial/final transcriptions before wake, Extended Voice, ambient context, Laya, Qwen, or Maestro.
- `[tts] self_listening_protection` (default true) and `listening_resume_delay_ms` (default 400).

### Notes
- Does not stop/restart Apple Speech. No acoustic echo cancellation. Voice barge-in while speaking is not supported in this release.
- Gate is driven by real `SpeechQueue` playback lifecycle (activate before `say`, hold across fragments, release after delay).

## [0.0.93] — 2026-12-14

### Fixed
- Declare `global _conversation` in the Pydantic AI orchestrate path so the module conversation pointer stays aligned with the session object (eval instrumentation previously read a stale blank Conversation).

### Notes
- Verifies 0.0.90-style cumulative limits still fail on turn 7; offset limits keep `effective_request_limit = carried + budget`.

## [0.0.92] — 2026-12-14

### Fixed
- Pydantic AI `UsageLimits` are offset by carried `Conversation.usage` so each user turn gets a fresh request/tool budget instead of a cumulative chat-wide cap.
- `UsageLimitExceeded` returns a calm user message and logs counters without conversation content.

### Notes
- Earlier tests used `message_history=` (usage starts at zero) or fewer than seven turns, so they missed the GUI `conversation=` path.

## [0.0.91] — 2026-12-14

### Added
- Settings → Input toggle **Speak replies** for local TTS (`[tts] enabled`), persisted to `config.toml`.

### Notes
- Default remains off. Voices stay `Mónica` / `Samantha` unless configured.

## [0.0.90] — 2026-12-14

### Added
- Practical voice validation path with ES/EN macOS voice selection (`Mónica` / `Samantha` defaults).
- Separate TTS timing marks: ack ready, say process start, speech-safe text, generation complete, speech completed.
- Spoken budget for long answers (sentence/char caps) without a second LLM.

### Changed
- Acknowledgements are not re-spoken when the final answer repeats the same line.

### Notes
- TTS remains disabled by default. GUI audible acceptance needs a human listen pass.
- No mascot changes.

## [0.0.89] — 2026-12-14

### Fixed
- Stream display/speech now gates on Pydantic AI `FinalResultEvent` so provisional text is not treated as the final answer.
- Turn text prefers the graph final `result.output` when the raw stream would diverge.

### Added
- Speech-safe output contract (`display_text` vs speakable chunks).
- Adaptive local TTS scheduler (fast / slow ack / long fragments) using macOS `say`.
- TTS disabled by default (`[tts] enabled=false` / `VEGA_TTS`).

### Notes
- Thinking parts and tool payloads are never spoken.
- No voice cloning. Mascot / session / logging rotation unchanged.

## [0.0.88] — 2026-12-14

### Fixed
- Stream reconstruction includes `PartStartEvent` TextPart content (root cause of 1229 vs 1230 mismatch).
- Final turn text prefers exact streamed reconstruction over `result.output.strip()`.
- Deterministic acknowledgements no longer treat bare "check" / "project" as Maestro work.
- GUI cancel handle is passed into Pydantic AI streaming as a callable cancel signal.

### Added
- Streaming reliability eval with strict joined==final, split ack/delta/tool latency, and cancel paths.
- Minimal GUI acceptance poll script (no mascot changes).

### Notes
- Local cancel does not commit partial conversation state and does not claim remote Maestro cancel.
- TTS is still not included.

## [0.0.87] — 2026-12-14

### Added
- Incremental Pydantic AI responses via `run_stream_events` (tool lifecycle preserved).
- Response-event contract and GUI progress fields for acknowledgements, text deltas, and tool activity.

### Notes
- Acknowledgements are deterministic and do not claim Maestro acceptance early.
- TTS is not included. Sync `stream=False` remains available.

## [0.0.86] — 2026-12-13

### Fixed
- Status questions use the verified request id and the fresh tool state. A remembered running state is not reused.
- Compaction keeps verbatim user statements from dropped turns in the rolling summary.
- A new conversation does not start Maestro work for an old status question.

### Notes
- A detailed user task is kept when the model expands it. Mock status lookups return completed.

## [0.0.85] — 2026-12-13

### Changed
- Compaction keeps tool runs that contain verified Maestro request ids, and puts a short rolling summary back into the message list.
- Short maestro_work prompts stay as the user task when the model expands them.
- Pydantic AI turns pass `conversation=` without a duplicate `conversation_id`.

### Notes
- Named projects are catalog identities. VEGA does not invent what they are about.

## [0.0.84] — 2026-12-13

### Added
- RAM-only Pydantic AI conversation session (one per process, no inactivity reset).
- Menu/API **New Conversation** (does not stop Always Listening or clear the voice buffer).
- Token-aware host compaction that keeps tool-call/result pairs together.
- Lifecycle events on `conversation.*` in `agent.jsonl`.

### Notes
- Host `RequestLedger` remains the source of Maestro ids. Compaction does not invent ids.
- Runtime `num_ctx` default is 32768. Errors do not wipe history.
- Rollback: `[agent] backend = "agent_local"`.

## [0.0.83] — 2026-12-13

### Changed
- Logs go under @logs/YYYY-MM-DD/@ by component (@app@, @ui@, @voice@, @routing@, @agent@, @vema@).
- Defaults: 10 MiB segments, 14-day retention, 500 MiB tree budget.

### Added
- Diagnostic export: @python scripts/collect_logs.py --last 30m@.
- Isolated test log trees when @VEGA_TEST_MODE=1@ (unless @VEGA_LOG_DIR@ is set).

### Notes
- Legacy @logs/vega.log@ files are not deleted. New events are not duplicated there.

## [0.0.82] — 2026-12-13

### Changed
- Default Qwen backend is `pydantic_ai` (`[agent] backend` and empty-config fallback).
- `agent_local` and `ollama_structured` remain selectable via config or `VEGA_AGENT_BACKEND`.

### Notes
- Rollback: `[agent] backend = "agent_local"` (or `ollama_structured`) and/or `VEGA_AGENT_BACKEND=agent_local`.

## [0.0.81] — 2026-12-13

### Changed
- Pydantic AI system prompt: VEGA as a conversational Mac assistant; tools are optional.
- Tool descriptions no longer imply every turn needs Maestro.

### Fixed
- General questions such as self-description were treated as incomplete because the old prompt was tool-routing only.

### Added
- Focused conversation eval: `scripts/eval_pydantic_ai_conversation.py`.

### Notes
- Default backend remains `agent_local`.

## [0.0.80] — 2026-12-13

### Added
- Aqua GUI acceptance harness for Pydantic AI (`scripts/gui_pydantic_acceptance.py`, LaunchAgent wrapper).
- Env opt-in `VEGA_AGENT_BACKEND` (does not change committed default).
- `VEGA_VEMA_MOCK=1` injects deterministic VEMA mocks on the Pydantic path.
- Shared mocks: `context/vema_mocks.py`.

### Notes
- Default backend remains `agent_local`. Do not promote `pydantic_ai` until GUI acceptance is reviewed.
- Live Maestro `/work` is not part of this harness.

## [0.0.79] — 2026-12-13

### Fixed
- Accidental Maestro `/work` from unsupported local commands (e.g. Open Safari) via host-side local-capability short-circuit and tool guard.
- Pydantic AI eval false negatives: context-free continue expects clarification; status_known scores JSON `ok` robustly.

### Added
- Fail-closed VEMA egress guard for automated tests (`context/vema_egress.py`); opt-in `VEGA_ALLOW_LIVE_VEMA=1` for explicit live calls.
- Host-level one-work-per-interaction duplicate suppression in Pydantic AI.
- Stage-1 safety tests: `tests/test_vema_isolation_079.py`.
- Incident notes: `docs/vema_isolation_079.md`.

### Changed
- Request-state wording: VEMA `running`/`queued` describe the request, not the project.
- Pydantic AI default tool/request bounds tightened (4 tool calls / 6 requests).

### Notes
- Default backend remains `agent_local`. Pydantic AI stays opt-in.
- Live Maestro integration tests require explicit `VEGA_ALLOW_LIVE_VEMA=1`.

## [0.0.78] — 2026-12-13

### Changed
- Pydantic AI tool schemas and host-side id checks. Project names are rejected as request ids. A validation error tells the model to use maestro_work. Default backend stays agent_local.

### Added
- RAM ledger of verified request ids for empty status follow-ups.
- Focused routing eval: scripts/eval_pydantic_ai_routing.py. Docs: docs/pydantic_ai_078.md.

## [0.0.77] — 2026-12-13

### Added
- Pydantic AI experimental backend (`backend = "pydantic_ai"`) with native VEMA tools and tool-result conversation memory.
- Agent Local prompt variants A0/A1; default `prompt_variant = "a1"` (A0 retained).
- Bounded A0/A1/B compare harness (`scripts/compare_agent_backends.py`) and `docs/agent_backends_comparison.md`.

### Changed
- Idle mascot ring drifts slowly (plus soft breath) so the gap no longer reads as a static C.

### Notes
- Baseline 57-case Agent Local report retained. Default backend remains `agent_local` (do not auto-promote pydantic_ai).

## [0.0.76] — 2026-12-13

### Added
- Agent Local reliability harness: `scripts/test_agent_local_harness.py` (memory, resume, tool-selection, tool-memory, isolation, long-context, security, live).
- Session lifecycle findings: `docs/agent_local_session_lifecycle.md`.
- Recommendation report: `docs/agent_local_harness_report.md`.

### Notes
- Harness run 2026-12-13: 36/57 passed. Tool-selection `maestro_work` weak (5/15); as-shipped tool-ledger writeback missing. No production behavior changes to mask failures.

## [0.0.75] — 2026-12-13

### Added
- Cursor **Agent Local** harness for Mac-local Qwen (`agent-local` + Ollama `qwen3.5:9b`).
- Host-boundary VEMA tools (`maestro_work`, status/meta/list) with JSON action contract.
- Config `[agent] backend` + `[agent_local]` (local_only, ephemeral sessions). Docs: `docs/agent_local.md`.

### Fixed
- Legacy `kind=query` no longer answers project investigations with session/catalog counts.

### Changed
- Default backend is `agent_local`; set `backend = "ollama_structured"` to roll back.

## [0.0.74] — 2026-12-13

### Changed
- Mascot eyes larger and wider-spaced (gap ≈ one eye width per operator reference).

## [0.0.73] — 2026-12-13

### Changed
- Mascot presence polish: canvas 84→128 CSS px, vivid cyan Idle, larger readable eyes, Astro Bot–style ambient blink/glance/scan/saccade motion.
- Slight `window_height` bump (580→620) for the larger header mascot.

## [0.0.72] — 2026-12-13

### Changed
- Mascot header size ~2× (canvas 42→84 CSS px) for stronger presence.

## [0.0.71] — 2026-12-13

### Added
- Procedural animated header mascot (cyan ring + eyes) with Idle / Listening / Thinking / Speaking geometries and operational variants.
- Focus-aware ambient gestures, Settings Appearance toggles (Animated / Ambient / Reduced Motion), and developer preview (force state + gestures).
- Offline-tested state mapper (`mascot_state.py`); docs in `docs/mascot.md`.

## v0.0.69

### Fixed
- Live voice/wake VEMA handoff now uses Smart Session `work()` without `hints.prefer=create` (was legacy `create_task`, which forced new Discord threads).
- `[vema] smart_session_client = true` in config.toml for live integration.
- Explicit force-create remains via `create_task` / `answer_vema_query(force_create=True)`.

### Tests
- Added `tests/test_vema_voice_smart_session.py` covering the CommandService voice path and HTTP body shape.

## [0.0.70] — 2026-12-13

### Fixed
- Record explicit conversational turns for `vema_task` (continuity for follow-ups).
- Classify HTTP `TimeoutError` as uncertain timeout (not “create failed” rejection).
- Single-flight semantic work per `interaction_id`; uncertain retries can reuse `client_request_id`.
- Poll `request_status` after timeout when possible; correlate logs with `interaction_id`.

### Changed
- Default VEMA HTTP timeout 20s → 45s (Gemma budget margin); recovery preferred over blind retry.


## [0.0.68] — 2026-12-13

### Changed
- Align VEMA work client with Maestro **v0.6.35** protocol: top-level `session_ref`,
  clarify continuation via `filters.clarify_request_id` + new idempotency key,
  parse `clarify_options`, treat `status_unavailable` as error (never create).
  `smart_session_client` remains **false** until live gateway UAT.


## [0.0.67] — 2026-12-13

### Changed
- Smart Session client: inject local `recent_N` aliases into the Qwen pack when the flag is on; short voice ordinals can answer a pending Maestro clarify without a new open-ended delegation.


## [0.0.66] — 2026-12-13

### Added
- VEGA-side Smart Session client prep (flagged off): continuation fields, RAM session-ref MRU, work session_ref hint, resolution adapter.


## [0.0.65] — 2026-12-12

### Changed
- **Default window taller** (≈580px) so Response + Last action fit without clipping.
- Main shell scrolls when content exceeds the window.
- **Settings** reorganized into Listen / Context / Maestro / Input tabs.


## [0.0.64] — 2026-12-12

### Fixed
- **Ambient memory always on (bounded):** when Temporal Context is enabled, every
  LLM pack includes a small recent hard-gap ambient window — not only phrases
  like "qué estaba diciendo". Fixes "ROJO" → "dime qué color he dicho".
- Phrase allowlists no longer gate whether ambient speech reaches Qwen.


## [0.0.63] — 2026-12-12

### Fixed
- **Conversation continuity:** every LLM pack includes the last few completed
  VEGA turns by default. Follow-up phrase allowlists no longer gate prior-turn
  injection (`want_history` only controls ambient TemporalBuffer packing).
- Richer privacy-safe `orch.pack` diagnostics (prior/buffer counts, hist range).


## [0.0.62] — 2026-12-12

### Changed
- **LLM-first routing:** after internal controls, Laya only decides supported
  local tools; every other non-empty request goes to Qwen via `route_request`
  (no conversational phrase allowlists). Soft misses / negation / unsupported
  shapes never execute tools.
- **Manual Run:** wake word optional; Always Listening still requires wake
  before dispatch (non-wake finals may fill Temporal Context).
- **Wake words:** centralized `WAKE_WORDS = (vega, jarvis)`; both names behave
  identically for Always Listening and Extended Voice. No `pega` / ASR aliases.
- Apple Speech `contextualStrings` include Vega + Jarvis hints.


### Fixed
- Qwen Maestro identity + `delegate_to_maestro` (prompt v3 / schema 0.2); stub transport honesty.

### Fixed

- Extended Voice: Apple wake-arm split (`VEGA` then `escucha esto` / `escúchame`) starts capture instead of firing a short command; trailing “he terminado” content still folds in after a capture limit error (Send/finish remains one-shot).

### Added

- Extended Voice Request Mode: deterministic start/finish/cancel phrases, ActiveRequestBuffer + capture UI (Send/Cancel), single pipeline submit of assembled multi-final requests; short Always Listening wake path unchanged (`[extended_voice]` limits).
- Orchestration: treat number/recall asks (“qué número dije”, “what number did I just say”) as needing HISTORICAL_CONTEXT so Qwen sees the temporal buffer instead of empty context.
- Apple Speech Always Listening: set `SFSpeechRecognitionRequest.contextualStrings` (`Vega`, `Oye Vega`, `Hey Vega`) on every recognition session (including restarts); no wake-matcher changes.
- Always Listening: dedicated live transcript (focus-safe) and wake-arm follow-through so Apple split finals auto-dispatch without pressing Run.
- After a Laya tool miss, soft utterances route to the LLM by default (Spanish chat/knowledge cues expanded); strong unknowns stay blocked.
- Always Listening preempts a stuck in-flight request on a new wake so the UI does not go silent until a toggle restart.
- Fix Always Listening UI: apply each wake result once (stop clearing the input every poll) and show feedback when a wake arrives while busy.
- Always Listening default recognition engine is Apple Speech (config.toml).
- VEGA identity + split trusted system prompts (FEAT 2508): `identity` / `behavior` / `orchestration` under `context/prompts/`; `load_trusted_system_prompt` with config-injected model/VEMA/temporal facts; `orch_prompt_version` in Details; monolith v1 archived.
- Orchestration acceptance e2e + validation checklist (FEAT 2506): `tests/test_orch_e2e.py` (tool / negation / general / recall / expand / empty / 2507 prompt probes); `docs/phase2_orchestration_validation.md`; optional homemac `scripts/orch_live_metrics.py` (latency / tokens / first-pass complete — measured only).
- Structured three-layer Qwen prompt (FEAT 2507): versioned `vega_llm_system_v1.txt`; selective history (general skips ambient; recall hybrid; time `retrieve_near`; follow-up prior VEGA turns); clear context drops conversation ring; reject `already_sent_to_llm`.
- Bounded VEGA LLM orchestration loop (FEAT 2504): `context/orchestrate.py` (`MAX_LLM_ITERATIONS=3`, FINAL ITERATION instruction, safe fallback); `retrieve_expand`; wake path wires `orchestrate_llm_query`; unit tests assert call caps and privacy (disabled/empty buffer).
- Structured Qwen JSON response contract (FEAT 2503): `context/llm_response_schema.json` + `llm_response.py` validator; `OllamaClient.chat_structured` with schema `format` + local validation (`think=false`); invalid JSON never treated as panel success.
- Hybrid initial context retrieve (`retrieve_hybrid_initial`, FEAT 2502): min 5 fragments + ~3200/5600 char budgets within hard_gap; `[context]` knobs; `answer_context_query` uses hybrid pack.
- Sentinel plan + AutoAgents queue FEAT 2501–2506 (Laya binary router + VEGA LLM orchestration).
- Typed lines without VEGA buffer into Temporal Context (no Qwen); wake still required for tools/LLM asks.
- Log typed Run wake/route/buffer to vega.log (submit.rejected_wake / submit.done).
- Temporal Context default on in config.toml / ContextConfig (survives rebuild resets of local toggles).
- Typed Run requires wake word VEGA; record typed wakes into temporal buffer; expand ES context paraphrases (estabamos); empty-buffer panel labeled System not Qwen Failed.
- Laya lightweight intent router (`local_tool` / `llm_general` / `llm_context` / `unknown`): post-reject heuristics + labelled ES/EN dataset (`tests/eval_laya_routes*.jsonl`), general Qwen path into Response Panel, route diagnostics in Details; VEMA stays separate (`docs/laya_intent_router.md`).
- VEGA Response panel in Liquid Glass UI: shows Qwen / Maestro replies with Generating / Completed / Failed / Timeout states, source labels, stale-request guard, and Details diagnostics (model + latency). Local tool results stay on Last action.
- Homemac Qwen 3.5 9B benchmark (`scripts/benchmark_qwen35.py`, `docs/qwen35_9b_benchmark.md`): conditional yes; Ollama client defaults `think=false` + `DEFAULT_MODEL=qwen3.5:9b`.
- Adopt Qwen 3.5 9B (`qwen3.5:9b`) as primary generative LLM (config + fallback); Laya stays tools-only.
- Phase 2C VEMA offline e2e: mocked Ollama sanitize → stub task id in UI result (`tests/test_vema_e2e.py`); manual checklist `docs/vema_validation.md` (live Maestro transport deferred).
- Phase 2C VEMA stub path (off by default): protocol doc + JSON schema, `StubMaestroClient`, Ollama sanitize to title/prompt, wake allowlist handoff after Laya miss, and Settings enable/dry-run/model (EN/ES).
- Phase 2C VEMA draft + AutoAgents FEAT queue 2101–2106 (stub wiring); 2101–2106 implemented (e2e untested pending 020).
- Header shows mark + VEGA; menu bar Always Listening is one working toggle.
- White VEGA mark in header + menu-bar status item (no literal VEGA title).
- macOS VEGA.app desktop + Spotlight launcher (scripts/rebuild-macos-app.sh).
- AutoAgents: skip inter-cycle sleep while the task queue still has work.
- Phase 2 e2e “what was I saying” path: synthetic timeline tests (`tests/test_context_e2e.py`) plus automated/manual checklist (`docs/phase2_validation.md`); prompt stays hard-gap windowed (no full retention dump).
- Phase 2 Settings: Temporal Context privacy controls (opt-in off by default, retention, clear now, EN/ES room warning).
- Phase 2 retrieval helpers (`retrieve_near`, recent cluster, prompt formatting) without embeddings or LLM.
- Local Ollama client + health check for context replies (`docs/phase2_ollama.md`).
- Opt-in Always Listening finals → RAM TemporalBuffer wire (partials never recorded).
- Wake router: tool-first Laya path, then allowlisted “what was I saying” / “qué estaba diciendo” via retrieve + Ollama (buffer text treated as untrusted data).
- Promote remaining Phase 2 FEATs 0002–0007 into AutoAgents queue (ordered 1401–1406).
- Phase 2 FEAT-0001: RAM-only `context.TemporalBuffer` (opt-in off; no listen wire).
- Promote Phase 2 FEAT-0001 to AutoAgents queue (0002+ remain in hold).
- Sentinel architecture review (`docs/phase2_sentinel_review.md`); hold FEAT AC/order amendments.
- Sentinel Phase 2 FEATs (hold) + `docs/phase2_sentinel_plan.md`.
- Phase 2 Temporal Context Engine **plan** in `docs/phase2_temporal_context.md` (documentation only; not implemented).
- autoagents factory under `agents/` (molded for VEGA stack and `main` integration branch).

### Changed

- Response Panel orchestration lifecycle (FEAT 2505): Thinking / Retrieving context / Finalizing placeholders (poll via `get_response_progress`); only final answer shown; Details gains orch diagnostics (route, model, iterations, chars/tokens, latency, status) without buffer text.
- Wake `llm` route uses bounded orchestration (≤3 structured Qwen calls + hybrid retrieve/expand) instead of the single-shot free-text stub (FEAT 2504).
- Laya top-level routes collapsed to binary `local_tool` / `llm` / `unknown` (FEAT 2501); wake path no longer branches on context vs general phrase allowlists; eval labels + docs updated.
