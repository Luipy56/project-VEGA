import os

# Stable unit-test defaults (see main.load_config local-merge skip).
# VEGA_TEST_MODE=1 skips config.local.toml so developer Qwen3/VEMA prefs cannot
# contaminate unit tests. Side effect: base config.toml leaves tts_qwen3 disabled
# while [tts] stays enabled, so a real SpeechScheduler would use Apple say.
# Real approved-voice coverage: tests/test_tts_qwen3_smoke_121.py (clears test mode).
os.environ.setdefault("VEGA_TEST_MODE", "1")
