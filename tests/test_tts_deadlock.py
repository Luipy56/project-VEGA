"""LocalTTSBackend must not deadlock on speak()->stop()."""

from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from context.tts_local import LocalTTSBackend


class SpeakLockTests(unittest.TestCase):
    def test_speak_stop_does_not_deadlock(self) -> None:
        backend = LocalTTSBackend(voice="Samantha")
        fake = Mock()
        fake.poll.side_effect = [0]
        with patch("context.tts_local.shutil.which", return_value="/usr/bin/say"):
            with patch("context.tts_local.subprocess.Popen", return_value=fake):
                ok = backend.speak("Hello.")
        self.assertTrue(ok)
        # Second call also stops prior proc under lock.
        fake2 = Mock()
        fake2.poll.side_effect = [0]
        fake.wait.return_value = 0
        with patch("context.tts_local.shutil.which", return_value="/usr/bin/say"):
            with patch("context.tts_local.subprocess.Popen", return_value=fake2):
                ok2 = backend.speak("Again.")
        self.assertTrue(ok2)


if __name__ == "__main__":
    unittest.main()
