# Phase 2B.3 audit - UAT core-exp-20261218-181219

Read-only investigation. No semantic fixes in this phase.

Source: `logs/vega-core-experimental/core_diag/turn-*.json` plus app TTS events for run `core-exp-20261218-181219`. Raw model JSON was not stored in those files. Parsed `speech` / `display` and the outgoing `CURRENT_REQUEST` / `AMBIENT_CONTEXT` blocks are the available evidence.

## 18:13:39 - "My favorite color is red."

File: `turn-43b0ca8971.json`

- Current request: `Mi color favorito es el rojo`
- Speech, display, and GUI text: `My favorite color is red.`
- Lengths match (25).
- Cause: model wording. The user stated a preference in first person. The model answered in first person (`My`) instead of second person. The harness did not rewrite the text. Ambient history already contained earlier preference lines.

## 18:14:51 - "Noche significa night."

File: `turn-ae65b2662d.json`

- Current request: `Qué significa noche`
- Speech: `Noche significa night.` (22 chars)
- Display and GUI text: `Night` (5 chars)
- Ambient included the earlier wake form `Qué significa noche, Vega?`
- Cause: model emitted a short `display` that differs from `speech`. GUI shows `display` when present. TTS speaks `speech`. The speech-as-default-display contract was not followed by the model output. The harness did not shorten the speech.

## 18:15:20 - inocentes / Tucker and Post

File: `turn-d4f760d7c2.json`

- Current request (STT): `Please , Explain, To Me, Dock, Compose inocentes`
- Ambient includes:
  - `Explícame en la tecnología Tucker con Post en una frase`
  - `Please Vega, Explain, To Me, Dock, Compose inocentes`
- Speech: `I cannot explain 'inocentes' in the context of Tucker and Post because that information is not available.`
- Display / GUI: `Unable to explain 'inocentes' in the context of Tucker and Post.`
- Cause:
  - STT: `Docker Compose` was finalized as `Dock, Compose inocentes`.
  - Memory / ambient: the earlier Tucker/Post line was packed as untrusted ambient context.
  - Model: treated the mangled current request plus that ambient line as one topic and refused.
  - Harness: did not invent Tucker, Post, or inocentes.

## 18:16:25 - Rejected turn-f56577f65d.json

File: `turn-f56577f65d.json`

- Current request: `Puedes explicarmelo con más detalle?`
- Model proposed action `system_status`.
- `execute_allowed` was false.
- Action result: `status=denied`, `error=execute_not_allowed`, message `Preview mode: operations not executed`.
- GUI text: `Operation not executed (execute_not_allowed).`
- `ok=false`, `validation_error=operation_not_successful`.
- Cause: harness authorization. Preview mode blocked the operation. This was not a silent model reply. The rejected model speech/display were kept only in the failure event payload keys, not as published speech.

## 18:16:36 - invented inability to explain Docker Compose

File: `turn-52fb071898.json`

- Current request: `Explicamelo con más detalle`
- Ambient includes the earlier Docker Compose correction `Sorry, i was meant to say: Docker Compose` and the rejected follow-up `Puedes explicarmelo con más detalle?`
- Speech: `I cannot provide a detailed explanation of Docker Compose. I can only offer brief definitions for supported topics.`
- Display / GUI: `Detailed explanation not available.`
- Cause: model. VEGA Core has no such topic limit. The previous turn failed because `system_status` was denied, not because Docker Compose is unsupported. The model invented a capability limit. This phase does not change the prompt.

## Speech length vs UI length

The GUI uses `display` when the model supplies it. TTS uses `speech`. In this UAT, the model often set a shorter `display`.

Examples from the same diag folder:

- noche: speech 22 / display 5 (`Night`)
- inocentes: 105 / 64
- Docker Compose: 86 / 14 (`Docker Compose`)
- later Docker inability: 115 / 35
- favorites: 58 / 17
- preferences: 53 / 33

When speech and display are equal, lengths match, as in the favorite-color turn. The mismatch is model output plus GUI preference for `display`, not a separate UI truncation step.

## TTS backend logged as none

UAT `vega_core.tts_backend_effective` events for this run recorded `backend=none` while `gen_s` was present (example 0.67) and chunk playback completed.

Cause: instrumentation. SpeechQueue uses `prepare_utterance` + `play_utterance`. Those methods set `last_gen_s` but left `Qwen3TtsBackend.last_path` at its initial value `none`. `speak()` did set `qwen3_en`, but the live queue path did not call `speak()` for these fragments. Playback itself succeeded. Phase 2B.3 records `qwen3_en` after a successful `play_utterance`.

## Observability gaps found before this phase

- Core turns did not call `log_conversation_exchange`, so `conversation.txt` / `conversation.jsonl` were missing for the UAT run.
- `core_diag` files lived in one shared folder and mixed runs.
- Diag JSON stored parsed speech/display, not raw model content.
- Ollama duration fields were dropped by the client parser.
- Transcript fields in component logs were often reduced to lengths.
- Diag writes were synchronous.
