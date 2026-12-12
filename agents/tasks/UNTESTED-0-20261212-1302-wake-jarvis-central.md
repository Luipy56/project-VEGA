# FEAT-0-20261212-1302-wake-jarvis-central

## Meta
- **Status:** untested (unit tests green; mic smoke pending)
- **Priority:** P0
- **Depends on:** FEAT router-llm-first-cleanup (may proceed in parallel after
  wake API is stable)
- **Host:** homemac

## What's wrong / Why
Only VEGA wake word today; Apple Speech needs JARVIS too. Aliases must be
centralized. Do **not** treat ASR mistakes like "pega" as wake words.

## One-sentence diff
Centralize wake-word names (VEGA + JARVIS by default) and wire them through
Always Listening, Extended Voice, and Apple Speech contextualStrings.

## Plan (coder)
1. Single constant/config for wake names: `vega`, `jarvis` (case-insensitive,
   word-boundary, Unicode-safe).
2. Update `listen/wake.py` + callers; no duplicate dispatch if both present.
3. Extended Voice start/finish/cancel phrases accept both names.
4. Swift listener `contextualStrings` includes Vega/Jarvis hints (brief §6).
5. Tests: brief §10 wake items 1–8 and Extended 26–27.
6. Rebuild VEGA.app and smoke with real mic when possible.

## Acceptance Criteria
- [ ] VEGA and JARVIS behave identically for wake strip + routing
- [ ] Wake-only → no empty LLM/Laya call
- [ ] No wake → no dispatch (temporal capture may continue)
- [ ] No `pega` / `ve a` aliases
- [ ] contextualStrings updated and applied on listener restart
- [ ] Unit tests green; document mic smoke results

## Testing instructions
```bash
cd ~/Repos/project-VEGA
.venv/bin/python -m unittest discover -s tests -p 'test_*wake*' -q
.venv/bin/python -m unittest tests.test_extended_voice -q
```
