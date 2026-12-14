"""Voice selection helpers for TTS."""

from __future__ import annotations

import unittest

from context.tts_local import detect_speech_language, resolve_voice


class VoiceTests(unittest.TestCase):
    def test_detect_spanish(self) -> None:
        self.assertEqual(detect_speech_language("Explica qué es un túnel SSH."), "es")

    def test_detect_spanish_with_punctuation(self) -> None:
        self.assertEqual(detect_speech_language("Hola. Sistemas nominales."), "es")

    def test_detect_english(self) -> None:
        self.assertEqual(
            detect_speech_language("Explain what a reverse SSH tunnel is."), "en"
        )

    def test_resolve_prefers_configured(self) -> None:
        voice, lang = resolve_voice(
            text="Hola mundo",
            configured="Kathy",
            voice_en="Samantha",
            voice_es="Mónica",
        )
        self.assertEqual(voice, "Kathy")
        self.assertEqual(lang, "es")


if __name__ == "__main__":
    unittest.main()
