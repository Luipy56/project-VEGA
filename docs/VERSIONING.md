# Versioning

Source of truth: `version.py` (`__version__`).

Current policy (operator):

* Start: **v0.0.1**
* **Patch** increments on every material update (default).
* **Minor** and **major** change only when the operator explicitly asks.
* Experimental worktree builds use a suffix, currently **`-fork`**
  (example: `v0.0.128-fork`). Installed release apps stay unsuffixed
  (example: `v0.0.118`).
* Always bump patch on a material change. The GUI title, Settings, and
  `--version` must show the new number so the operator can see that the
  running build changed.

## Commands

```bash
# every update (default)
./scripts/bump_version.py

# operator only
./scripts/bump_version.py --minor
./scripts/bump_version.py --major
./scripts/bump_version.py --set 1.0.0
./scripts/bump_version.py --set 0.0.128-fork
```

Show version:

```bash
./run.sh --version
```

Agents shipping a material change should bump patch in the same commit unless the operator asked for minor/major. Keep the `-fork` suffix on this experimental worktree.
