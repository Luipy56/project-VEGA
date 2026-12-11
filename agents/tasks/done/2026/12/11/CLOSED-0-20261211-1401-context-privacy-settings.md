---
## Closing summary (TOP)

- **What happened:** FEAT 0004 / task 1401 delivered Temporal Context privacy settings (opt-in, retention, clear) and tester marked PASS.
- **What was done:** Settings UI + `ui.py`/`context/config_io.py` wire for enable, retention minutes, clear-on-disable, and EN/ES room warning; persisted under `[context]` in `config.toml`.
- **What was tested:** 44 unit tests OK; smoke_ui_launch OK; ACs for default-off, clear, disable-clears, bilingual privacy copy all PASS; no listen wire in this FEAT.
- **Why closed:** All acceptance criteria passed; tester overall PASS; GitHub issue #0 is a Sentinel placeholder (no `gh` close).
- **Closed at (UTC):** 2026-12-11 13:06
---

# FEAT-0-20261211-0004-context-privacy-settings

## GitHub Issue
- **Number:** 0
- **Title:** Settings: opt-in context, retention, clear now (EN/ES copy)
- **URL:**
- **Labels:** `phase2,context,2a,sentinel`
- **Created:** 2026-12-11
- **Note:** No GitHub issue #0 exists; label/`gh issue comment` skipped (Sentinel placeholder).

## Meta
- **Status:** `closed` (test PASS)
- **Generated:** 2026-12-11T12:30Z
- **Priority:** P0
- **Assigned Agent:** `010-feature-coder` → `020-test` → `030` → `040`
- **Depends on:** FEAT-0-20261211-0001 (before listen wire 0002)
- **Source:** Human Sentinel brief (2026-12-11) — Phase 2 Temporal Context
- **Version at dump:** `0.0.19`
- **Sentinel watch:** `sentinel-vega-phase2-20261211`

## Queue (operator 2026-12-11)

- Promoted with the rest of Phase 2 hold → active `agents/tasks/` queue.
- Process **one FEAT at a time** in filename order (`1401` … `1406`).
- Do **not** start this FEAT if an earlier `FEAT-0-20261211-14xx-*.md` still exists (not yet WIP/UNTESTED/CLOSED).
- Respect `Depends on` in Meta.

## Research
- See `docs/phase2_sentinel_plan.md` and `docs/phase2_temporal_context.md`.

## What's wrong / Why
Privacy must be explicit because non-wake speech is retained temporarily.

## One-sentence diff
Settings: opt-in context, retention, clear now (EN/ES copy).

## Plan (010)
**Root cause / approach:** Settings panel toggles `context.enabled`, retention minutes, Clear context button calling buffer.clear(). Copy warns about other people in the room. Persist via existing config_io patterns. Keep Liquid Glass compact.


**Files (likely):**
- `ui_assets/index.html`, `app.js`, `styles.css`
- `ui.py` / config bridge
- `listen/config_io.py` or equivalent


**Skills / docs to skim:**
- `AGENTS.md`, `docs/phase2_sentinel_plan.md`, `docs/phase2_temporal_context.md`
- `docs/stability_audit.md` (do not break Always Listening)

**Out of scope:** Maestro 2C; embeddings; disk persistence; cloud LLM; changing wake matching rules; implementing later FEATs in this same PR.

## Acceptance Criteria
- [x] Default shows context off
- [x] Clear empties buffer immediately
- [x] Turning context **off** clears the buffer immediately
- [x] Copy warns about other people in the room (EN and ES)
- [x] smoke_ui_launch OK; no layout blow-up

## Sentinel review (2026-12-11)
- Promote/implement **before** FEAT 0002 so opt-in UI exists prior to recording wire.

## Implementation notes (010 — 2026-12-11)
- Added `context/config_io.py` (`update_context_toml`, minutes↔seconds helpers).
- `ui.py` holds shared `TemporalBuffer`; API: `get_context_settings`, `set_context_enabled` (clear-on-disable), `set_context_retention_minutes`, `clear_context`. Persist to `[context]` in `config.toml`.
- Settings “Temporal Context” section: toggle, retention select (5/15/30/60), Clear button; EN/ES privacy copy (locale-switched; both strings present in HTML `data-en`/`data-es`).
- Fixed empty-buffer falsiness: use `is not None` when injecting `TemporalBuffer` into `VegaApi` ( `__len__` made `or` drop empty buffers).
- Tests: `tests/test_context_privacy.py`; UI presence asserts in `test_ui_launch_order`.
- No listen/ wire in this FEAT. GitHub issue #0 missing — skipped `agent:wip` / issue comment.


## Testing instructions (020)
1. `.venv/bin/python -m unittest tests.test_context_privacy tests.test_context_buffer tests.test_core tests.test_laya_guards tests.test_wake tests.test_ui_launch_order -q`
2. `./scripts/smoke_ui_launch.sh`
3. Manual: open Settings → Temporal Context; confirm toggle starts **off**; enable; Clear context now; disable and confirm status shows buffer cleared
4. Confirm EN/ES privacy hint mentions other people in the room / otras personas en la habitación (switch Listen language)
5. FAIL if `listen/` was modified for this FEAT, or if disable does not clear

### 010 self-check (2026-12-11)
- Step 1: OK (44 tests)
- Step 2: OK (`SMOKE OK: UI launched without Cocoa abort`)
- No listen/ wire edits for recording


## Status
| Phase | Status |
|-------|--------|
| Created | ready (queued) |
| Development | done 2026-12-11 |
| Testing | PASS 2026-12-11 |
| Closed | pending 030 |

## Test report

1. **Date/time (UTC):** 2026-12-11 13:05:25Z start → 13:06:00Z end. Log window: `logs/vega.log` around smoke (`app.started` 14:05:33+01:00 / version 0.0.24).
2. **Environment:** macOS homemac (darwin), branch `main`, local venv `.venv`. No Docker/compose. No production deploy.
3. **What was tested:** FEAT 0004 / task 1401 privacy settings — unit suite from Testing instructions, `smoke_ui_launch`, AC checks (default off, clear, disable-clears, EN/ES room warning), FAIL gate on listen/ scope for this FEAT.
4. **Results:**
   - Unit suite (`tests.test_context_privacy` + buffer/core/guards/wake/ui_launch_order): **PASS** — `Ran 44 tests in 0.244s` OK
   - `./scripts/smoke_ui_launch.sh`: **PASS** — `SMOKE OK: UI launched without Cocoa abort (exit=0)`
   - Default context off: **PASS** — `config.toml` `[context] enabled = false`; `test_default_off` + UI assets assert `#context-enabled`
   - Clear empties buffer: **PASS** — `test_clear_empties_buffer`
   - Disable clears buffer immediately: **PASS** — `test_disable_clears_immediately` (`ui.py` `set_context_enabled` → `self.context.clear()` when off)
   - EN/ES room warning copy: **PASS** — `index.html` `data-en` contains "other people in the room"; `data-es` contains "otras personas en la habitación"
   - smoke / no layout blow-up: **PASS** — smoke OK; Settings section "Temporal Context" + controls present in HTML/`test_ui_launch_order`
   - FAIL if listen/ modified for this FEAT: **PASS** (not applicable fail) — uncommitted `listen/manager.py` edits belong to separate UNTESTED task 1404 (listen-buffer-wire); this FEAT notes explicitly "No listen/ wire"
5. **Overall:** **PASS**
6. **Product owner feedback:** Opt-in Temporal Context settings behave as specified: off by default, clear and disable both empty the RAM buffer, and bilingual privacy copy warns about other people in the room. Ready for closing reviewer; remaining Phase 2 UNTESTED tasks (1402–1405) still need their own tester cycles.
7. **URLs tested:** N/A — no browser (local pywebview Mac app).
8. **Relevant log excerpts:**
```
{"ts": "2026-12-11T14:05:33.557+01:00", "level": "INFO", "component": "ui", "event": "app.started", "pid": 14412, "version": "0.0.24"}
SMOKE OK: UI launched without Cocoa abort (exit=0)
Ran 44 tests in 0.244s — OK
```

### Status update
| Phase | Status |
|-------|--------|
| Testing | done 2026-12-11 — PASS |
| Closed | pending 030-closing-reviewer |

