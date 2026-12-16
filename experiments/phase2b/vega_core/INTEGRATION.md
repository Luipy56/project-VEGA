# Integration / live UAT proposal (not executed)

Wait for review before any of the following.

1. Keep Core on `vega/v1-phase2b-harness` until an integration GO.
2. Provider adapter: map `ollama_client.chat` → VegaCore provider dict (`content` + `usage`).
3. Pass `num_ctx` / `num_predict` from `Budget`.
4. Set `execute_allowed` from trusted GUI/Preview state only.
5. Wire `on_event` to existing MQ + TTS (ack optional; final required for speech).
6. Ambient: bind `TemporalBufferAdapter` or `clock_fn=monotonic_clock`.
7. Do not enable product `smart_session_client` or Maestro ops from this experiment alone.
