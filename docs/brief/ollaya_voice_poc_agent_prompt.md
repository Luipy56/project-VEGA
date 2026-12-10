# Build Ollaya Voice: a small local macOS voice-command PoC

## Mission

You are my coding agent, running on my Mac. Implement and test a small working application, not just a proposal or a static UI.

The application should let me press a button, say a short command in English or Spanish, see the transcription and selected intent, and execute one predefined macOS action. A text input must exercise the same decision and execution path without requiring the microphone.

**Pipeline: microphone → local speech recognition → Ollaya decision model → fixed Python tools → visible result.**

Target: my Apple Silicon Mac, expected to be an M4 Pro. Inspect the actual machine, available memory, macOS version, Python installation and existing Ollaya setup before choosing compatible dependencies. Do not assume a particular memory size or installed inference backend.

Keep the implementation small, readable and easy to change. Use Python for the application and Bash only for installation/startup where useful. Prefer Tkinter/ttk for the window. All speech recognition and decision inference must run locally after the initial dependency and model downloads.

Read the repository's existing instructions and inspect its contents first. **Create the application under `./ollaya-voice/` in this workspace.** Keep the existing prompt and mockup as reference material outside the application directory. Preserve unrelated work. If an earlier `assistant.py` prototype is present elsewhere, inspect it as a rough reference, not as a verified implementation. Remove its conversational features from this PoC's execution path.

Proceed through research, implementation and validation autonomously. Make ordinary reversible implementation decisions yourself. Ask only when a genuine missing requirement, unavailable permission or destructive change blocks progress. A macOS permission dialog may require my interaction; finish whatever can be completed independently and identify the exact blocked step.

## 1. Scope

Build only:

- One small desktop window with recording controls, a typed-command field and useful status information.
- Local speech-to-text, initially using MLX Whisper.
- Ollaya as the decision runtime, initially using the explicit `laya:multilingual` model.
- A compact bilingual intent catalogue.
- The fixed macOS actions listed below.
- A visible preview/execution switch, focused evaluation, and simple install/run instructions.

No Ollama, conversational model, generative planner, chat history, TTS, wake word, always-on listening, global keyboard remapping, autonomous computer-use loop, browser automation, screen analysis, database, Docker, Electron or web frontend in this version. Whisper is used only for transcription; “no generative AI” here means no conversational LLM or generative planning stage.

The supplied UI mockup is a design reference, not a requirement to use web technologies. Do not turn this into a platform or a plugin framework.

## 2. First review existing implementations

**Before implementing the corresponding components, inspect these projects and their relevant source files. Prefer maintained packages and small reusable patterns over inventing infrastructure.**

Keep the initial review within roughly **30 minutes**. Prioritize Ollaya’s API documentation, MLX Whisper and the relevant Jev Voice implementation. Skim Kev Voice and Jev CUA for useful UI, cancellation and execution patterns. Clone only when inspecting the source would answer a concrete implementation question. You can revisit a specific source later when you encounter a real blocker.

Record a short note for each project in `docs/reuse_notes.md`: what you inspected, the useful implementation or pattern, what you will reuse, what you will omit, and the version or commit examined. Check the current license before copying source and preserve required attribution. Where reuse permission is unclear, use architectural observations rather than copying code. Do not run another project's installer merely to read its source.

### Ollaya: required runtime and API contract

- Repository: <https://github.com/ollaya-dev/ollaya>
- Quickstart: <https://ollaya.dev/docs/quickstart>
- API: <https://ollaya.dev/docs/api>
- Laya model documentation: <https://ollaya.dev/library/laya>
- Modelfile reference, if useful: <https://ollaya.dev/docs/modelfile>

Review installation, local model availability, typed choice questions, rejection handling and diagnostic fields. Inspect the installed version and make a real local request before wiring the full application. Check the actual Apple Silicon backend instead of assuming that every model uses MLX. A Modelfile can package questions and configuration; creating one is not weight training. The simplest direct API integration is sufficient.

### Jev Voice: closest Python voice-to-tools reference

Repository: <https://github.com/Aryan-stark/jev-voice>

This project combines Python, local whisper.cpp transcription, a hosted Jev classifier and an optional Ollama planner. Review its separation of audio capture, transcription, decision questions, native actions and status display. Its README identifies modules such as `jev_voice/audio.py`, `stt.py`, `brain.py`, `actions.py`, `tools.py` and `overlay.py`; verify current paths in the checkout.

Use it to understand practical macOS action handling and failure reporting. Its hosted classifier, planner, wake-word behavior and keyboard remapping are outside this PoC. Read relevant source instead of importing the whole application.

### Kev Voice: compact UI and local decision integration

Repository: <https://github.com/martinbowling/kev-voice>

This is a Swift application with a local Kev backend. Review the compact interface, asynchronous state updates, cancellation, answer validation and native execution boundary. Useful starting points described in its README include `Sources/Views.swift`, `AppModel.swift`, `Core.swift`, `MacControl.swift` and the speech modules.

It is a reference for behavior and design, not an existing Ollaya/Tkinter implementation. Keep our runtime as Ollaya. Do not port the full Accessibility discovery or multi-step loop. Check upstream provenance as well as the current license before copying material derived from another project.

### Jev CUA: inspect the interaction and observed-result pattern

- Repository: <https://github.com/ronadin2002/jev-cua>
- Architecture: <https://github.com/ronadin2002/jev-cua/blob/main/docs/architecture.md>

This Swift controller discovers macOS actions and sends decisions to hosted Jev through OpenRouter or TypeSafe. Study how it shows the current request, action, cancellation and observed result. Do not bring its cloud calls, continuous listening, dynamic screen catalogue or repeated observe/act loop into this fixed-command PoC. Verify current reuse permissions before copying code.

### MLX Whisper: use the maintained transcription implementation

- Official directory: <https://github.com/ml-explore/mlx-examples/tree/main/whisper>
- README: <https://github.com/ml-explore/mlx-examples/blob/main/whisper/README.md>

Use `mlx-whisper` as a dependency. Review its Python API, supported audio input, model selection and caching. The `path_or_hf_repo` argument accepts a model location; a remote model identifier can trigger a download. Resolve and cache a multilingual checkpoint during setup, then verify local operation.

The earlier proposed starting checkpoint was `mlx-community/whisper-large-v3-turbo`; verify the identifier, compatibility and memory use before adopting it. A smaller multilingual checkpoint is acceptable if measured latency or memory use warrants it. Do not choose an English-only checkpoint for this bilingual PoC.

Optional fallback reference only if MLX Whisper presents a concrete blocker: <https://github.com/ggml-org/whisper.cpp>. Do not implement two STT backends speculatively.

The review is a prerequisite to implementation, not a reason to stop with a research report. Continue directly into the working application.

## 3. Initial tools and exact behavior

Implement eight fixed tools and one `unknown` outcome. Each tool must be a named Python function with a predictable result. The classifier selects an identifier; it does not invent code or arbitrary arguments.

| Identifier | Example commands | Required behavior |
| --- | --- | --- |
| `chrome_open` | “Open Chrome”; “Switch to Chrome”; “Abre Chrome” | Bring an existing usable Chrome window forward. Launch Chrome if needed; create a usable window if the app has none. Repeating this command must not keep adding windows. |
| `chrome_new_window` | “Open a new Chrome window”; “Abre una ventana nueva de Chrome” | Request a new normal Chrome window. Distinguish this from opening/focusing the application and avoid creating duplicate windows through the launch sequence. Respect Chrome's normal session restoration. |
| `terminal_open` | “Open Terminal”; “Abre Terminal” | Bring the standard macOS Terminal app forward, launching it if needed. Reuse an existing usable window, or create one if the app is running without windows. |
| `terminal_new_window` | “Open a new Terminal window”; “Abre una ventana nueva de Terminal” | Create a fresh interactive Terminal window. Never execute dictated text as a shell command. |
| `finder_open` | “Open Finder”; “Abre Finder” | Bring Finder forward with a usable window. Reuse an existing one where possible; repeating the command must not keep adding windows. |
| `volume_up` | “Turn up the volume”; “Sube el volumen” | Increase output volume by 10 percentage points, clamped to 100. Unmute as part of this action. |
| `volume_down` | “Turn down the volume”; “Baja el volumen” | Decrease output volume by 10 percentage points, clamped to 0. Preserve the existing mute state. |
| `volume_mute` | “Mute the sound”; “Silencia el sonido” | Set mute to true. This is idempotent, not a mute/unmute toggle. |
| `unknown` | Unsupported, ambiguous or non-action requests | Never dispatch a tool; UI state is `Rejected`. |

“Open Chrome” and “switch to Chrome” deliberately share one tool. Do not add a competing `chrome_focus` classification with effectively identical behavior.

**Rejection vs Preview:** `unknown`, a model score below the acceptance threshold, or an invalid/malformed/truncated response must **never** reach tool dispatch. Use UI state `Rejected` for these cases. `Preview` means a valid supported action was selected while execution was disabled. Do not treat a rejected decision as a successful no-op tool run.

One utterance means one action. Multiple requests, arbitrary percentages, scheduling, shell commands and unsupported applications are outside this catalogue. Do not silently drop part of a request to execute the closest supported fragment.

Use native app commands and fixed AppleScript snippets before considering UI automation. Use subprocess argument arrays, timeouts and captured errors. Never interpolate transcribed text into shell or AppleScript source, and never use `shell=True` for dispatch.

Read volume/mute back after changes. For window actions, verify the relevant result through a dependable native query where available. A successful process exit does not by itself prove the intended window state. Report “request sent” when only submission is established; reserve “completed” or “verified” for an observed result. Report unavailable apps, denied Automation access and output devices without adjustable software volume clearly.

## 4. Tiny interface

Create one compact, resizable window, approximately 460–520 pixels wide. Use restrained styling, readable labels and ordinary native controls. Tkinter/ttk is the default; do not spend this PoC building custom window chrome or complex animation.

The accompanying mockup illustrates the layout. Its scores, timings and connection states are simulated. The real application must show actual observations or an em dash while a value is unavailable.

[Open the interactive interface reference](ollaya_voice_mockup.html). It is a standalone visual demo with simulated responses, not an implementation of speech recognition or Ollaya classification. Do not copy its demonstration routing into the application. The table below specifies the interface even if the HTML is not attached.

| Window area, top to bottom | Contents |
| --- | --- |
| Header | `Ollaya Voice`, small `PoC` label. |
| Readiness | Ollaya reachable, decision model available/loading, and STT available/loading. Keep service reachability separate from model readiness. |
| Main state | Ready, Recording, Transcribing, Deciding, Executing, Completed, Preview, Rejected, Cancelled or Error. |
| Recording feedback | Elapsed recording time plus a static indicator or a **real** microphone-level meter. The mockup waveform is a visual reference only — do not copy it as fake live telemetry. |
| Transcript | The recognized phrase, clearly visible and selectable where practical. |
| Decision/result | Selected intent, model score and a short execution or rejection result. |
| Primary controls | `Start recording`, changing to `Stop & process`; a `Cancel` control while a request is active. |
| Text test | One text field and a `Run` button. Enter submits only while this field has focus. |
| Execution mode | One visible `Execute actions` switch, initially off. Off means preview only. |
| Details, collapsible | STT, decision and tool timings; API `confidence`; model/version; error details; optional raw response for debugging. |

When execution is enabled, recognized supported actions should run directly. Do not add a confirmation dialog for every volume adjustment or application launch. Show the execution mode clearly and return to preview mode on a fresh launch.

**Model score** is `probabilities[selected_choice]` from the Ollaya choice answer. Show the separate API `confidence` value only in Details. Do not present either as measured accuracy or a guarantee of correctness. Optional Laya diagnostic `extras` can wait until the core pipeline works. Do not show guessed readiness, fake performance numbers or a decorative moving waveform as if they were real telemetry.

Keep Tk and widget updates on the main thread. Run blocking audio preparation, inference, HTTP and subprocess work outside UI callbacks, returning events through a queue polled with `after()`. See the [Tkinter threading documentation](https://docs.python.org/3/library/tkinter.html#threading-model).

Allow only one active request. Disable duplicate submission while processing. Cancellation or closing the window must invalidate pending results so that a late response cannot launch a tool. Snapshot execution permission when a request is submitted and check the current mode again immediately before dispatch: both must permit execution. A request submitted in preview must stay non-executing even if the switch is enabled while inference runs. Check cancellation immediately before dispatch too. If a native action has already been sent, cancellation stops remaining work; do not falsely claim it undid that action.

## 5. Audio and transcription

Use button-controlled recording: one click starts, another ends and processes the utterance. Do not add continuous speech detection or a global shortcut initially.

- Capture mono audio using `sounddevice` or an equally small, justified dependency.
- Query the input device's supported/default sample rate. Convert to the STT model's expected format with a proper resampler when necessary.
- Keep the audio callback lightweight; do not run inference or update Tk there.
- Use a configurable recording limit, initially 15 seconds. Release the microphone on stop, cancellation, error and exit.
- Handle no device, denied access, device errors, silent/empty recordings and an empty transcript. None should reach tool execution.
- Use English/Spanish transcription without translating commands to another language. Allow a simple language setting if automatic detection performs poorly on very short phrases.
- Cache/load the model without freezing the window. Display loading separately from warm transcription time.
- Keep recordings in memory or remove temporary audio after use. Persist raw recordings only when explicitly requested for debugging.

Use the [sounddevice stream reference](https://python-sounddevice.readthedocs.io/en/latest/api/streams.html) for the actual capture API. Validate the chosen MLX Whisper input path rather than assuming every decode dependency is necessary or already installed.

## 6. Ollaya integration and decision boundary

Default runtime URL: `http://127.0.0.1:11435`. Default model: **`laya:multilingual`** (explicit tag; do not rely on the `laya` router for this PoC). Keep both in configuration. Prefer the documented native `POST /api/decide` endpoint for this Python client; do not introduce a compatibility SDK unless it simplifies verified reuse.

Build one compact `choice` question from the supported identifiers, concise descriptions and `unknown`. The documented request uses `model`, `state` and `questions`; choice answers expose the selected choice and probabilities. Verify this against the installed [API contract](https://ollaya.dev/docs/api), including errors, truncation status and duration units. Do not paste an assumed response schema from an earlier prototype.

At the application boundary, validate the expected answer structure, known identifier and finite score values before selecting a tool. Reject malformed, truncated or incompatible responses, low-score decisions, `unknown`, empty input, cancelled requests and service failures — these must never reach tool dispatch (`Rejected`). Surface a useful error rather than improvising an action. Keep HTTP calls local, bypass environment proxies for loopback requests and do not follow a redirect to a remote service.

Use one configurable acceptance threshold, initially `0.80` as a development setting. Select and document the threshold using development examples, then measure it on separate evaluation phrases. The [Laya model documentation](https://ollaya.dev/library/laya) warns that the multilingual model's scores are not already refit for this workload; a high score is not a guarantee of correct intent.

Expose stage timings measured on this Mac. Separate first-load time from warm requests, and distinguish local round-trip time from any server-reported inference time. No performance promise should be inferred from another project's benchmark.

Do not silently replace Laya with another model, introduce a keyword-only classifier or fall back to a hosted API. If evaluation exposes a weakness, improve the compact catalogue and report the remaining issue. Keep Ollaya model selection configurable so a later comparison remains easy.

## 7. The small “training” step

For this PoC, “training” means **configuring the catalogue and evaluating behavior**. Do not start a weight-training or fine-tuning pipeline.

Create `intents.json` containing stable identifiers, concise behavioral descriptions and a few representative English and Spanish development examples. Use descriptions and selected examples only through fields actually supported by Ollaya. A local `examples` field is application data, not a presumed API feature.

Do not send every example on every request. Keep the decision question small enough for the actual model context. Store development phrases separately from held-out evaluation phrases, and keep catalogue ordering stable.

Build an evaluation set with at least two fresh English and two fresh Spanish paraphrases per supported tool, plus at least 12 rejection cases. Include close distinctions and natural phrasing, not only exact copies of the catalogue examples.

Rejection cases should cover requests such as:

- “Don't open Chrome.”
- “No abras Terminal.”
- “How do I open Chrome?”
- “The tutorial says ‘open Chrome’.”
- “Open Chrome and lower the volume.”
- “Set the volume to 37 percent.”
- “Mute Slack notifications.”
- “Open Safari.”
- “Run this shell command.”
- “What is Docker?”
- An unclear fragment, and empty input.

Expected behavior is rejection without executing a supported fragment. Catalogue instructions alone do not prove this works: measure it. Keep any necessary guards small and documented rather than building a general natural-language parser.

Evaluation must never launch tools. Report correct classifications, accepted-correct decisions, wrong accepted decisions and abstentions separately. An assistant that rejects every request must not be reported as accurate. If a held-out set is repeatedly used to tune behavior, label it a development set and add fresh final cases.

## 8. Suggested file structure

Use approximately this structure. The diagram groups root files by purpose; only `tests/` and `docs/` below are subdirectories. Merge files when that makes a smaller, clearer implementation.

```mermaid
flowchart LR
    R["ollaya-voice/"] --> A["main.py, ui.py, speech.py, decision.py, tools.py"]
    R --> B["config.toml, intents.json"]
    R --> C["requirements.txt, install.sh, run.sh, README.md"]
    R --> T["tests/"]
    R --> D["docs/"]
    T --> T1["test_core.py"]
    T --> T2["eval_intents.jsonl"]
    D --> D1["reuse_notes.md"]
    D --> D2["validation.md"]
```

| File | Responsibility |
| --- | --- |
| `main.py` | Bootstrap, shared command lifecycle, simple CLI modes and dependency wiring. |
| `ui.py` | Tk window, main-thread state updates and controls. |
| `speech.py` | Capture, audio preparation and local transcription. |
| `decision.py` | Ollaya client, catalogue conversion and decision validation. |
| `tools.py` | Fixed native actions and result checks. |
| `config.toml` | Local endpoint, model, STT checkpoint/language, thresholds and recording/volume settings. |
| `intents.json` | Catalogue and bilingual development examples. |
| `tests/test_core.py` | Focused checks for decision rejection, cancellation, preview mode and dispatch boundaries. |
| `tests/eval_intents.jsonl` | Held-out intent/rejection cases for real Ollaya evaluation. |
| `docs/reuse_notes.md` | Brief source review and reuse choices with links. |
| `docs/validation.md` | Actual environment, test results, timings and remaining limitations. |
| `README.md` | Installation, start commands, permissions, examples and troubleshooting. |

No generic event bus, plugin loader, persistence layer or deep package hierarchy is needed.

## 9. Installation and startup

Create a repeatable `install.sh` and `run.sh`. Reuse an existing compatible Ollaya installation. Use a project virtual environment and one dependency specification; record the exact versions validated. Do not modify the macOS system Python or install unnecessary services.

Check that the chosen Python can open a Tk window before completing setup. Explain the appropriate fix if its distribution lacks Tk. Detect Apple Silicon and incompatible Python environments clearly.

Download required model files during explicit setup, with visible progress. Pull **`laya:multilingual`** through the documented CLI or `/api/pull`; do not rely on a decision request to download it (Ollaya does not pull models as a side effect of `/api/decide`). Use the current official Ollaya instructions instead of inventing installation flags. The launcher should check the local service/model and either reuse it or start a project-owned process if appropriate. Do not kill or reconfigure an existing Ollaya service; only clean up a process the launcher owns.

Handle the actual **Microphone** and **Automation** (Apple Events) permission prompts encountered on this Mac. Identify the requesting terminal, IDE or application accurately, and distinguish permission failures from implementation bugs. Do not request Accessibility, screen recording or full disk access just because an upstream reference uses them.

The intended usage should remain approximately:

```bash
./install.sh
./run.sh
```

Provide a simple non-GUI text mode and classification-only evaluation mode, for example:

```bash
./run.sh --text "Abre Chrome" --dry-run
./run.sh --evaluate tests/eval_intents.jsonl
```

These are desired entry points for the scripts you create, not claimed upstream Ollaya options. The text path must reuse the actual decision and dispatch logic. Evaluation is always non-executing.

Document the Microphone and Apple Events/Automation permissions actually encountered by this Python launch method. If macOS attributes a permission to the terminal or IDE that launches Python, explain the observed behavior precisely.

After setup, verify the assistant's transcription and classification with external network access unavailable. Use a controlled process-level test or a coordinated manual check; do not disable the Mac's network, change global firewall settings or interrupt the coding agent's connection. Report the exact method, distinguishing cache/offline-mode checks from real network isolation. Opening Chrome itself can generate Chrome traffic; distinguish that from the assistant's inference requests. Do not silently fetch models or call cloud services during ordinary use.

## 10. Implementation sequence

1. Inspect the Mac/project and review the referenced source. Record concise reuse decisions.
2. Bring up the small UI immediately with honest readiness states and typed input.
3. Verify a real Ollaya request, wire the intent catalogue and run typed preview commands.
4. Implement the native tools and their distinct window/volume behaviors.
5. Add recording and local transcription through the same command path.
6. Handle loading, cancellation, errors and non-executing preview mode.
7. Run focused automated checks and real Mac smoke tests; fix concrete failures.
8. Finish installation instructions and the measured validation report.

Do not stop after the mockup, a successful HTTP request or mocked tests. Complete as much of the real end-to-end loop as the available hardware and permissions allow.

## 11. Validation and acceptance

Use a small set of meaningful checks. Do not spend the PoC building a large test framework or aiming at an arbitrary coverage percentage.

### Automated boundaries

- Preview mode and classification evaluation never execute a tool.
- Unknown, malformed, truncated, low-score, failed and cancelled decisions never reach dispatch.
- One accepted request dispatches at most once, even after repeated button clicks or a late worker result.
- Closing the UI or cancelling a pending request prevents subsequent dispatch.
- Volume bounds and mute behavior match the specified policy.

### Real Mac checks

- The UI stays responsive during actual model loading, transcription and decision inference.
- English and Spanish spoken commands reach the same intent path as typed commands.
- Microphone denial, silence and an unavailable Ollaya service produce visible, recoverable errors.
- Chrome and Terminal behave correctly when closed, already running, and running without a usable window. Inspect existing state without closing my working windows.
- New-window commands create the intended additional window without our launch logic duplicating it.
- Volume and mute are read back. Restore the original volume/mute after testing.
- Cached models support offline inference after setup.

For the labelled catalogue test, aim for at least 90% correctly accepted supported requests and zero incorrect accepted actions on the final small rejection set. These are **goals**, not numbers to manufacture by tuning against the final test set. Report the actual counts and failing examples. Do not lower the threshold merely to make the acceptance rate look better.

Record cold-start and warm stage timings with the sample count and environment. Do not require a fabricated millisecond target before measuring this machine. If one supported intent is unreliable, leave it preview-only or visibly unavailable, document why and the failing cases, and keep working on the rest instead of concealing the limitation.

## 12. Final handoff

Deliver the runnable code, install/run scripts, configuration, small intent catalogue, focused checks and concise documentation.

Your final response must state:

1. The exact commands to install and launch it.
2. What works, including the supported actions and execution-switch behavior.
3. Which upstream implementations you reviewed and what you reused.
4. The Python, Ollaya, STT package and model versions actually tested.
5. Separate results for mocked tests, real Ollaya decisions, microphone transcription and native macOS execution.
6. The English/Spanish evaluation counts, rejection failures, and measured cold/warm timings.
7. Any remaining permission step, unavailable device, unreliable intent or other blocker, with a precise next action.

Include a screenshot of the real running UI if your environment supports it. Clearly distinguish that screenshot from the supplied design mockup.

**Finish this small loop well: hear a short command, classify it locally, run one fixed tool, and show what actually happened.**
