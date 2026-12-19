# Rollback — VEGA 0.0.131

## Fast rollback

```bash
cd ~/Repos/project-VEGA
git fetch --tags
git checkout v0.0.130
```

Restart the Aqua / VEGA process after checkout.

## Notes

- 0.0.130 AuthorizedMaestroEgress + Maestro `resume_only` remain the safety floor.
- 0.0.131 adds confirmation determinism; rolling back restores LLM-interpreted confirmation behavior.
- Do not enable any legacy unsafe work bypass (none ships).
