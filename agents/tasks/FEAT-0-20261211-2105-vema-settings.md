# FEAT-0-20261211-2005-vema-settings

## GitHub Issue
- **Number:** 0
- **Title:** Settings: VEMA enable + dry-run + model field (EN/ES)
- **Labels:** `phase2c,vema,sentinel`
- **Created:** 2026-12-11

## Meta
- **Status:** `ready-for-dev` (queued)
- **Priority:** P1
- **Depends on:** FEAT-0-20261211-2002
- **Sentinel watch:** `sentinel-vega-phase2c-20261211`

## Queue (operator 2026-12-11)

- Phase 2C / VEMA stub wiring. Model + live transport TBD.
- Process one FEAT at a time in filename order (2101-2106).
- Do not start if an earlier FEAT-0-20261211-21xx still exists.

## What's wrong / Why
Operators need an explicit opt-in before voice can enqueue Maestro work (even stub).

## One-sentence diff
Settings: VEMA enable + dry-run + model field (EN/ES).

## Plan (010)
Settings panel section “Maestro (VEMA)”: enable, dry-run, ollama model text field, transport display (stub). Persist via config_io / toml. Compact Liquid Glass. Default enable false.

**Out of scope:** implementing non-stub transports in UI beyond a read-only label.

## Acceptance Criteria
- [ ] Defaults off
- [ ] EN/ES copy present
- [ ] smoke_ui_launch OK
- [ ] Values round-trip config.toml

## Testing instructions (020)
1. `./scripts/smoke_ui_launch.sh`
2. Unit/config round-trip if added
