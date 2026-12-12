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




class JarvisWakeTests(unittest.TestCase):
    def test_jarvis_open_chrome(self):
        d = extract_command("Jarvis, open Chrome")
        self.assertTrue(d.activated)
        self.assertEqual(d.command.lower(), "open chrome")

    def test_jarvis_anywhere(self):
        d = extract_command("Abre Chrome, Jarvis")
        self.assertTrue(d.activated)
        self.assertEqual(d.command, "Abre Chrome")

    def test_jarvis_only(self):
        d = extract_command("JARVIS")
        self.assertFalse(d.activated)
        self.assertEqual(d.reason, "wake_only")

    def test_jarvisville_ignored(self):
        d = extract_command("Jarvisville")
        self.assertFalse(d.activated)

    def test_pega_not_wake(self):
        d = extract_command("Pega, open Chrome")
        self.assertFalse(d.activated)

    def test_both_wakes_strip_once(self):
        d = extract_command("Vega jarvis abre Chrome")
        self.assertTrue(d.activated)
        # First match removed only; remaining may still contain the other name.
        self.assertIsNotNone(d.command)
        self.assertEqual(d.command.count("Vega") + d.command.count("vega"), 0)

if __name__ == "__main__":
    unittest.main()
