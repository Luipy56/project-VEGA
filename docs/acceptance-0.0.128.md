# VEGA 0.0.128 human acceptance

Do not auto-pass. Keep `safe_session_continuity = false` in production until gates pass.

With flag **on** (local test config only):

- [ ] Malicious/mistaken Qwen `session_ref` cannot select another thread
- [ ] Malicious/mistaken Qwen `force_create` cannot create a session
- [ ] No binding → resolve candidates, ask confirm, no `/work` yet
- [ ] Confirm → resume same thread / Cursor session
- [ ] Follow-up with binding → direct resume (no expensive resolver)
- [ ] Project switch → new confirmation
- [ ] Invalid / closed session_ref → reject, no silent fallback
- [ ] Discord still shows `[source:vema]` from gateway (not prompt text)
- [ ] Flag off → legacy VEMA behavior unchanged
