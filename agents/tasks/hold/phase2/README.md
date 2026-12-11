# Phase 2 hold queue (`sentinel-vega-phase2-20261211`)

**Do not promote** until Luipy reviews. AutoAgents should not drain this folder automatically.

Architecture review: `docs/phase2_sentinel_review.md` (2026-12-11).

## Order (amended)

1. `FEAT-0-20261211-0001-context-buffer-core.md`
2. `FEAT-0-20261211-0004-context-privacy-settings.md` (after 0001; **before** listen wire)
3. `FEAT-0-20261211-0003-temporal-retrieval.md` (after 0001; parallel OK)
4. `FEAT-0-20261211-0005-ollama-local-client.md` (parallel OK)
5. `FEAT-0-20261211-0002-listen-buffer-wire.md` (after 0001 **and** 0004)
6. `FEAT-0-20261211-0006-context-wake-router.md` (after 0002 + 0003 + 0005)
7. `FEAT-0-20261211-0007-what-was-i-saying-e2e.md` (after 0004 + 0006)

**0001 promotion:** only after amended ACs in that FEAT; still leave 0002+ in hold.

Plan: `docs/phase2_sentinel_plan.md`.

**Promoted:** FEAT-0001 moved to `agents/tasks/` (2026-12-11). Remaining FEATs stay in hold.
