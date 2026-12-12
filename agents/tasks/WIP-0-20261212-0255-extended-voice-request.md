
## Test report

1. **Date/time (UTC):** 2026-12-12 03:01:40 → 03:02:45 UTC. Log window: `logs/vega.log` ~04:01:23–04:01:41 local (+01).
2. **Environment:** branch `main` (synced via `./scripts/git-sync-development.sh`); v0.0.58; local homemac, no compose/`BASE_URL`; `.venv` unittest + `./scripts/smoke_ui_launch.sh`. GitHub issue #0 — skipped `gh` labels/comments.
3. **What was tested:** Offline suite from Testing instructions (extended_voice / wake / wake_arm / listen_buffer_wire / orchestrate / recall_number_context) + overlay unit set (`test_core`, `test_laya_guards`, `test_wake`, `test_ui_launch_order`) + smoke UI; static confirm of `#extended-capture` / Send-Cancel API / `[extended_voice]` config; log skim for `extended.*` phase events. Live Apple Speech mic checklist **not** executed (no spoken AL session in this agent run).
4. **Results:**
   - Offline unit (`tests.test_extended_voice` + wake/wake_arm/listen_buffer_wire): **PASS** — 43 tests OK (0.238s).
   - Offline unit (`tests.test_orchestrate` + `tests.test_recall_number_context`): **PASS** — 27 tests OK.
   - Overlay unit (`test_core` / `test_laya_guards` / `test_wake` / `test_ui_launch_order`): **PASS** — 25 tests OK.
   - `./scripts/smoke_ui_launch.sh`: **PASS** — `SMOKE OK: UI launched without Cocoa abort (exit=0)`.
   - Control phrases / multi-final assemble / single finish / cancel / no `on_command` while capturing / partials / AL-off cancel / temporal separation: **PASS** — covered by `tests.test_extended_voice` (incl. `test_no_qwen_during_capturing`); logs show `extended.start`→`append`→`finish|cancel` and `wake.activated` via `extended:voice_finish` / `extended:ui_send` / `always_listen_off`.
   - UI chrome wired (Send/Cancel, `#extended-capture` independent of `#command`): **PASS** — present in `ui_assets/*` + `ui.py` `extended_voice_finish` / `extended_voice_cancel` (not live-rendered with mic).
   - Live mic checklist (AL Apple: start → multi-sentence pauses → finish; cancel path; short idle command; `#command` focus; optional Whisper): **FAIL** — not run; cannot close per task instructions.
5. **Overall:** **FAIL** — failed criterion: Live mic checklist (020) on homemac Apple Speech.
6. **Product owner feedback:** Offline Extended Voice path looks solid at v0.0.58 (units + smoke + phase logs). Closing is blocked only by the required spoken Apple Speech checklist. Operator (or next 020 with mic) should run the six live steps, then rename WIP→UNTESTED when ready for a pass close — no product code change indicated from this run.
7. **URLs tested:** N/A — no browser.
8. **Relevant log excerpts:**
```
{"event": "extended.start", "engine": "apple"}
{"event": "extended.append", "text_len": 14, "engine": "apple"}
{"event": "extended.cancel", "reason": "voice_cancel", "engine": "apple"}
{"event": "extended.cancel", "reason": "always_listen_off", "engine": "apple"}
{"event": "extended.finish", "text_len": 59, "via": "voice_finish"}
{"event": "wake.activated", "command_len": 59, "via": "extended:voice_finish"}
{"event": "extended.finish", "text_len": 16, "via": "ui_send"}
{"event": "wake.activated", "command_len": 16, "via": "extended:ui_send"}
```
