# Validation — project-VEGA Pre-PoC

## Phase status

- **Phase 1A:** mic → MLX Whisper → Ollaya → tools (completed; live smoke recorded).
- **Phase 1B:** **text / macOS Dictation** → Ollaya → tools (default). Optional **MLX Whisper** restored behind Settings with isolated subprocess.
- Catalogue, threshold (`0.55`), and guards: **frozen**.
- Preview-only: `chrome_new_window`, `terminal_new_window`.

## Input model (1B)

| Path | Status |
| --- | --- |
| Typed text in Command field + Enter/Run | Primary; automated tests cover pipeline |
| macOS Dictation into focused WebKit `<textarea>` | Default speech path; no Apple Speech API in-app |
| MLX Whisper (optional) | Isolated `speech.whisper_worker` subprocess; install via `./install-whisper.sh` |

Enter submit is deferred ~280 ms and re-armed while the field is still changing so Dictation can finish committing before classify.

## Phase 1A live mic smoke (historical)

See prior table: Open Chrome / Abre Terminal / Sube el volumen (model miss) / Open Finder executed / Open Safari guard-rejected. Mic auth was verified `authorized`.

## Supported-set breakdown (frozen snapshot)

| Layer | Result |
| --- | --- |
| Raw top-label correct | 22 / 32 |
| Pipeline OK | 18 / 32 |
| Execution-eligible correct | 11 / 32 |
| Guard hits on supported set | 0 |

Rejection JSONL files are **development/regression** only (not independent final eval).

## Phase 1B checks

| Check | Result |
| --- | --- |
| Unit tests | **11 passed** |
| Typed CLI dry-run | `Open Chrome` → Preview `chrome_open`; `Open Safari.` → Rejected (guard) |
| UI text insert + Enter settle → decide | Simulated dictation-style chunked insert of `Abre Terminal` reached pipeline (model score can still fall under frozen 0.55) |
| macOS Dictation prefs present | `DictationIM*` keys present on this Mac |
| Physical Dictation key → field | **Confirmed** (Phase 1B Tk) — user dictated “Open Chrome” → Preview `chrome_open` @ 0.9995. Redesign keeps a native WebKit text field + same settle/Enter path; re-confirm Dictation on the new window when convenient. |
| Liquid-glass UI redesign | **Done** — pywebview + WKWebView vibrancy; screenshot `docs/ui_screenshot.png`; CLI Preview path verified |
| Dual speech + Whisper isolation | **Done** — Dictation default; Whisper mode switch spawns no worker; worker only on Record→Stop; isolation unit tests added |
| Idle isolation (measured) | VEGA main RSS ~120 MB; **0** `speech.whisper_worker` processes; `mlx_whisper` not in main `sys.modules` |
| Live mic → isolated Whisper | Mic `authorized` (MacBook Pro Microphone); peak≈0.005 / callbacks>0; stop→worker load+transcribe ~2.3s; worker exits (`worker_running=False`) |
| Cancel mid-worker | SIGTERM process group; no lingering `whisper_worker` |

## Automated boundaries

`python -m unittest tests.test_core tests.test_speech_isolation -v`


## Phase 1.1 — Always Listening

Implementation choice:

* Host macOS 15.7.9 cannot run Swabble's SpeechAnalyzer pipeline (macOS 26-only).
* VEGA ships `bin/vega-listener` (Swift `SFSpeechRecognizer` + `requiresOnDeviceRecognition=true`).
* Wake gate in Python (`listen/wake.py`): wake token must start the utterance; incidental mid-sentence "Vega" is ignored.

Automated:

* `python -m unittest tests.test_wake tests.test_core -v`

Manual (operator mic):

* [ ] "Open Chrome" ignored
* [ ] "VEGA, open Chrome" / "VEGA, abre Chrome" activate
* [ ] Wake-only ignored
* [ ] Works while Chrome focused / window hidden
* [ ] Menu bar quit releases mic
* [ ] Execute off → preview only


## UI launch smoke

`./scripts/smoke_ui_launch.sh` starts the Liquid Glass window briefly and fails if macOS aborts with `CGSConnectionByID` (menu bar created before Cocoa init).
