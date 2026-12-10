# Versioning

Source of truth: `version.py` (`__version__`).

Current policy (operator):

* Start: **v0.0.1**
* **Patch** increments on every material update (default).
* **Minor** and **major** change only when the operator explicitly asks.

## Commands

```bash
# every update (default)
./scripts/bump_version.py

# operator only
./scripts/bump_version.py --minor
./scripts/bump_version.py --major
./scripts/bump_version.py --set 1.0.0
```

Show version:

```bash
./run.sh --version
```

Agents shipping a material change should bump patch in the same commit unless the operator asked for minor/major.
