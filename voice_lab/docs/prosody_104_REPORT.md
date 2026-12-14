# VEGA Prosody 104 — comparison (Voice A)
Offline experiment only. **Defaults unchanged.** No merge/deploy.
Voice: `Daniel`. RVC Voice A: `{'index_rate': 0.5, 'protect': 0.5, 'filter_radius': 3, 'pitch': 0}`.
## Diagnosis
- Config `[tts] rate` is commented (`# rate = 175`) → production passes `rate=None` → macOS `say` default.
- Probe WPM (10 words): default ≈ **204.1**; B uses `-r 160`.
- Current chunking: speech-safe splits on sentence end; this paragraph reaches say as **5** chunk(s) (flush remaining if no terminal split).
- Punctuation is preserved into `say`; EN RVC does not add pauses unless present in source audio or inserted by this offline C assembler.
## Variants
| Variant | rate | chunks | say_s | rvc_s | RVC convert Σs | say pauses | rvc pauses |
|---|---:|---:|---:|---:|---:|---:|---:|
| A_baseline | None | 1 | 33.929 | 33.92 | 1.598 | 39 (5160ms) | 18 (3780ms) |
| B_rate | 160 | 1 | 37.306 | 37.3 | 2.626 | 44 (5900ms) | 23 (4440ms) |
| C_rate_prosody | 160 | 7 | 37.938 | 37.85 | 3.438 | 47 (6350ms) | 24 (4760ms) |

## Files
- `A_baseline` say: `/Users/luipy/Library/Caches/vega-voice-lab/samples/prosody_104/A_baseline_say.wav`
- `A_baseline` rvc: `/Users/luipy/Library/Caches/vega-voice-lab/samples/prosody_104/A_baseline_rvc.wav`
- `B_rate` say: `/Users/luipy/Library/Caches/vega-voice-lab/samples/prosody_104/B_rate_say.wav`
- `B_rate` rvc: `/Users/luipy/Library/Caches/vega-voice-lab/samples/prosody_104/B_rate_rvc.wav`
- `C_rate_prosody` say: `/Users/luipy/Library/Caches/vega-voice-lab/samples/prosody_104/C_rate_prosody_say.wav`
- `C_rate_prosody` rvc: `/Users/luipy/Library/Caches/vega-voice-lab/samples/prosody_104/C_rate_prosody_rvc.wav`

## TTFA note
`offline_first_clause_s` is generation time to first chunk file, not Aqua playback latency.

## Stop
No production pacing/config changes applied.
