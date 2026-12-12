# FEAT-0-20261212-1302-router-llm-first-cleanup

## Meta
- **Status:** untested (unit tests green; mic smoke pending)
- **Priority:** P0
- **Depends on:** none
- **Catalog project:** project-VEGA
- **Host:** homemac

## What's wrong / Why
Routing accumulated hardcoded follow-up phrases, special cases, and legacy
`unknown`/dump paths. Laya was overloaded with conversation classification.
Goal: one authoritative route — internal control → Laya tools (conservative) →
Qwen (default). No conversational allowlists. Soft Laya misses → LLM.

## One-sentence diff
Replace multi-path intent routing with a single LLM-first fallback after
conservative local-tool detection; delete obsolete branches.

## Plan (coder)
1. Audit `context/intent_route.py`, `ui.py` CommandService routing, Always Listening
   dispatch, Extended Voice, and any wake dump/discard paths.
2. Implement conceptual `route_request`: internal → Laya tool (safe) → Qwen.
3. Remove follow-up phrase allowlists from orchestration routing decisions
   (keep temporal retrieve heuristics only if still needed for packing, not for
   whether LLM runs).
4. Ensure Laya `unknown`/low-confidence/malformed → Qwen or safe non-executing
   fallback; never tool execution.
5. Align Always Listening, Manual Run, Extended Mode on the same router.
6. Regression tests per brief §10 (tool + LLM fallback + lifecycle).
7. Do **not** add VEMA features in this FEAT.

## Acceptance Criteria
- [ ] Soft Laya miss / unknown → Qwen (no silent dump)
- [ ] Negation / unsupported / multi-action still block tools
- [ ] No required special phrase to reach LLM
- [ ] Manual Run works without wake word
- [ ] Always Listening still requires wake word before routing
- [ ] Unit tests green for routes 9–21 and lifecycle 22–25 from brief
- [ ] Docs/CHANGELOG note the architectural cleanup

## Testing instructions
```bash
cd ~/Repos/project-VEGA
.venv/bin/python -m unittest tests.test_intent_route tests.test_orchestrate -q
# plus new tests added by this FEAT
```
