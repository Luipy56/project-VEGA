import unittest

from listen.wake import extract_command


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

    def test_vega_volume_es(self):
        d = extract_command("VEGA, sube el volumen")
        self.assertTrue(d.activated)
        self.assertIn("volumen", d.command.lower())

    def test_wake_only(self):
        d = extract_command("VEGA")
        self.assertFalse(d.activated)
        self.assertEqual(d.reason, "wake_only")

    def test_incidental(self):
        d = extract_command("I was looking at Vega yesterday.")
        self.assertFalse(d.activated)
        self.assertEqual(d.reason, "incidental")


if __name__ == "__main__":
    unittest.main()
