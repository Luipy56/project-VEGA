import unittest

from listen.wake import extract_command
from listen.config_io import normalize_engine, normalize_locale


class WakeTests(unittest.TestCase):
    def test_open_chrome_ignored(self):
        d = extract_command("Open Chrome")
        self.assertFalse(d.activated)

    def test_vega_open_chrome(self):
        d = extract_command("VEGA, open Chrome")
        self.assertTrue(d.activated)
        self.assertEqual(d.command.lower(), "open chrome")

    def test_vega_abre_chrome(self):
        d = extract_command("VEGA, abre Chrome")
        self.assertTrue(d.activated)
        self.assertEqual(d.command, "abre Chrome")

    def test_wake_anywhere(self):
        d = extract_command("Abre Chrome, VEGA")
        self.assertTrue(d.activated)
        self.assertEqual(d.command, "Abre Chrome")

    def test_veganos_ignored(self):
        d = extract_command("Veganos")
        self.assertFalse(d.activated)

    def test_vega_volume_es(self):
        d = extract_command("VEGA, sube el volumen")
        self.assertTrue(d.activated)
        self.assertIn("volumen", d.command.lower())

    def test_wake_only(self):
        d = extract_command("VEGA")
        self.assertFalse(d.activated)
        self.assertEqual(d.reason, "wake_only")


class LocaleConfigTests(unittest.TestCase):
    def test_normalize_locale(self):
        self.assertEqual(normalize_locale("es"), "es_ES")
        self.assertEqual(normalize_locale("en-US"), "en_US")

    def test_normalize_engine(self):
        self.assertEqual(normalize_engine("whisper_vad"), "whisper")
        self.assertEqual(normalize_engine("apple"), "apple")


if __name__ == "__main__":
    unittest.main()
