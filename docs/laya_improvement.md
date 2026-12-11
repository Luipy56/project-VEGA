# Laya / Ollaya classification improvement (VEGA)

## Goal

Raise reliability of the **existing** intent catalogue (EN+ES) without new intents, without unsafe false accepts, and without pretending Modelfile examples fine-tune weights.

## What Laya actually receives

Always Listening strips the wake token first (`listen/wake.py`). Classification runs on the remaining command text (e.g. `abre Chrome`, not `VEGA abre Chrome`).

The `/api/decide` body sends `instructions` + per-option `criteria` strings only. Catalogue `examples` were previously **unused**; they are now appended into criteria text.

## Baseline (pre-change, `intents` v1, threshold 0.55)

From `main.py --evaluate tests/eval_intents.jsonl` (pipeline Preview/Completed correct):

| Metric | Value |
|--------|-------|
| Supported correct | 18/32 (**56.25%**) |
| Reject false accepts | 0/12 |
| Model | `laya:multilingual` |

Prior docs (`docs/supported_breakdown.json`) matched: raw top≈69%, pipeline≈56%.

## Changes made (incremental)

1. **Criteria rewrite** (`intents.json` ← experimental v2): sharper open vs new-window vs volume vs reject distinctions; bilingual cues inside descriptions.
2. **Examples → criteria**: `decision._criteria_text` appends up to 8 examples into each option string.
3. **New-window cue remap** (`guards.remap_new_window_without_cue`): if the model picks `*_new_window` without a new/another/ventana cue → demote to `*_open` when the app is named, else `unknown`. Category-level fix for the new-window magnet (including garbage → `chrome_new_window`).
4. **Client score temperature** `0.7` (`config.toml` / catalogue): scales probabilities after the API response; **argmax unchanged**; sharpens under-confident correct scores toward threshold `0.55`. This is calibration for thresholding, not a claim of higher raw accuracy.
5. **Eval harness**: `scripts/eval_laya.py` + held-out set `tests/eval_heldout.jsonl` (independent of catalogue examples).

## Independent held-out results (post-change)

`scripts/eval_laya.py --dataset tests/eval_heldout.jsonl` (37 supported + 11 reject):

| Setting | Raw top | Pipeline accept correct | False accepts |
|---------|---------|-------------------------|---------------|
| v2 + remap, T=1.0 | 81.1% | **83.8%** | 0 |
| v2 + remap, T=0.7 (deployed) | 81.1% | **89.2%** | 0 |

`main.py --evaluate tests/eval_heldout.jsonl` with deployed `score_temperature=0.7`: **89.2%** supported correct, **0** reject false accepts.

Reject sets (`eval_intents` reject block + `eval_reject_fresh.jsonl`): **0 false accepts** at T=0.7 and at threshold 0.50.

Regression `eval_intents.jsonl` remains harder (~56–69% depending on temperature); several rows overlap early PoC failure modes. Held-out is the primary generalization check.

## Calibration / fine-tuning investigation

| Path | Result |
|------|--------|
| Ollaya `CALIBRATION` in Modelfile | Supported: per-type temperatures. Not baked into a derived model yet; client T=0.7 used instead for reversible experiments. |
| Client temperature scaling | Deployed at **0.7**. Does not change argmax; improves threshold pass-rate. |
| Real weight fine-tuning | **Not performed.** Laya ships as ONNX in Ollaya; Modelfile/`examples` do **not** update weights. Training would need upstream HF weights + a separate train/export pipeline, then `ollaya create`/`pull`. `laya:typed-decisions` is English-focused and not a drop-in for this bilingual macOS catalogue. |

## Safety preserved

- No new intents; tools/dispatcher unchanged.
- Lexical reject guards unchanged in spirit; only new-window demotion added.
- `chrome_new_window` / `terminal_new_window` remain preview-only in `CommandService`.
- Acceptance threshold stays **0.55**.

## Rollback

```bash
cp experiments/laya/intents_v1_baseline.json intents.json
# set score_temperature = 1.0 in config.toml
# revert guards remap + decision temperature if needed
```

## Remaining failures (held-out, typical)

- Very short volume (`Silencio`) under threshold.
- Vague Finder paraphrases (`Saca el Finder`, `I need Finder up`).
- Occasional open vs new-window swaps when cues are weak (often still a safe Chrome/Terminal open).

## Repro

```bash
cd ~/Repos/project-VEGA
.venv/bin/python scripts/eval_laya.py --dataset tests/eval_heldout.jsonl --intents intents.json --out /tmp/heldout.json
.venv/bin/python main.py --evaluate tests/eval_heldout.jsonl
.venv/bin/python -m unittest tests.test_laya_guards tests.test_core -q
```
