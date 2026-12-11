# VEGA agent loop

Orchestrator: `./agents/agent-loop.sh` (autoagents). Config: `agents/autoagents.env` (from `.example`).

## Roles (enabled)

| Step | Prompt | VEGA notes |
|------|--------|------------|
| 001 | `001-gh-reviewer.md` | GitHub issues → `FEAT-*.md`. No Docker containers. |
| 008 | `008-enhancement-reviewer.md` | Weekly improvements → `FEAT-0` / `NEW-0` (docs, eval, reliability). |
| 010 | `010-feature-coder.md` | Feature-sized FEAT tasks. |
| 002 | `002-coder/CODER.md` | NEW/WIP implementation. |
| 012 | `012-feature-coder-handoff.md` | WIP → UNTESTED. |
| 020 | `020-test.md` | unittest + smoke + Laya eval when relevant. |
| 030 | `030-closing-reviewer.md` | Archive CLOSED → `tasks/done/YYYY/MM/DD/`. |
| 040 | `040-committer.md` | Changelog + commit + push **main**. |

Disabled by default: 005 marketing, 007 quality, log-monitor.

## Empty-loop rule

Do not commit stamp-only noise when the task queue is empty (upstream autoagents fix). Do not rewrite 005/008 stamps on skipped cycles.

## Task pipeline

See `agents/TASKS-README.md`. Sync branch with `./scripts/git-sync-development.sh` before status changes.
