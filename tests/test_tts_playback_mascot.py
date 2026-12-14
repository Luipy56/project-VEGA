"""TTS playback snapshot fields for mascot Speaking wiring."""

from __future__ import annotations

import unittest

from context.tts_local import SpeechQueue


class TtsPlaybackSnapshotTests(unittest.TestCase):
    def test_snapshot_exposes_speaking_active(self) -> None:
        q = SpeechQueue()
        snap = q.snapshot()
        self.assertIn("speaking", snap)
        self.assertIn("active", snap)
        self.assertFalse(snap["speaking"])
        self.assertFalse(snap["active"])
        self.assertEqual(snap["queued"], 0)


if __name__ == "__main__":
    unittest.main()
