# VEGA 0.0.129 human acceptance

Do not auto-pass.

Verify **effective** flag (Settings / bootstrap `vema.safe_session_continuity`), not only `config.toml`.

With flag **false** (default ship):

- [ ] `maestro_work` refuses with lock message; no remote `/work`
- [ ] Model `force_create` / `session_ref` cannot bypass

With flag **true** (local acceptance only):

- [ ] First ask → confirmation options; no remote work yet; English spoken confirm text
- [ ] User confirms → resume/create only then; ack spoken in English
- [ ] Follow-up uses confirmed binding
- [ ] Operator wording forwarded (not rewritten essay)
- [ ] GUI leaves busy after local confirm turn (not stuck delegated)
- [ ] Invalid/unbound session_ref rejected for meta

Prompt modularization is **out of scope** (see 0.0.130 plan).
