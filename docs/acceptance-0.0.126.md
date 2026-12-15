# VEGA 0.0.126 human acceptance

Do not auto-pass.

- [ ] Version v0.0.126 from Finder
- [ ] Control label is **S/N** (not STOP/NEXT)
- [ ] During LLM generation: one S/N shows Stopping..., cancels only that turn, next runs
- [ ] During TTS synth / playback: same idempotent behavior
- [ ] During queue handoff: double-click does NOT cancel Bravo then Charlie
- [ ] After next active is visible, a deliberate second S/N may cancel that turn
- [ ] FIFO audio, Reference B voice, GUI 3.0, and per-epoch drain still work
