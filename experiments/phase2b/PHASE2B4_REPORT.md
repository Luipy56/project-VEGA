# Phase 2B.4 report

Branch: `vega/v1-phase2b-harness`
Baseline commit: `8d75958` (Phase 2B.3 observability and the uncommitted UAT baseline)
No live inference. No production deploy.

## Prompt

- Before: 1561 chars, 42 lines
- After: 840 chars, 25 lines
- The new file is the verbatim resource from the Phase 2B.4 GO. No extra instructions were added.

## Effective payload

Fixture: conversation already contains the favorite-color turn and the night turn. Request: `Cual era mi color y mi número favorito?`

- Before, with the previous direct commands also copied into ambient: 1872 chars, about 468 tokens. `Mi color favorito es el rojo` appeared twice.
- After, ambient keeps only the ambient-only line `mi número favorito es el 27`: 1102 chars, about 275 tokens. The color command appears once. The current request appears once. The favorite number remains available.

## Provenance

- Non-wake finalized speech is stored with `source=ambient` and an utterance id.
- Wake commands, armed follow-through, and typed input are not copied into ambient memory.
- Core packing skips `direct`, `typed`, `wake`, and `command` sources by metadata.
- Unrelated ambient speech, retention, Clear, and request-only injection stay in place.

## Conversation integrity

- `[operation_failure] execute_not_allowed` is no longer written as assistant dialogue.
- The failure stays in operational state and diagnostics.
- After delivery, history stores the text the user received: spoken text when speech exists, otherwise display text.
- Silent turns keep the `[silent_turn]` boundary.
- Display-only stores the display text and does not speak.

## Postprocessing audit

These existing steps can still replace or split a valid model response. This phase did not add a new router or a language retry.

- `_english_gate` can replace non-English speech or display with the English policy error. That heuristic can affect proper names, literal requested text, and translations.
- `_tts_speak_text` can speak the display text when speech is non-English and display is English.
- GUI shows `display` when the model provides it. Speech remains the TTS default.
- A denied operation replaces the model text with `Operation not executed (...)`.
- A Reference B TTS failure can append a failure notice to the GUI text.

## Offline checks

- Core offline suite: 37 OK
- `tests.test_phase2b4_context`, 2B.3 observability, wake/typed, and experimental gates: 32 OK
- Diagnostic export test from Phase 2B.3 still passes
- No semantic model success was simulated

## Manual UAT

Relaunch `VEGA Core Experimental`. The launcher still starts the experimental Core path with diagnostics on. Version after this change: `0.0.134-fork`.
