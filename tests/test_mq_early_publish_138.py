"""0.0.138: validated MQ outcome is visible before speech drain."""

from __future__ import annotations

import threading
import time
import unittest

from context.message_queue import MessageQueue


class EarlyPublishTests(unittest.TestCase):
    def test_outcome_published_before_speech_finishes(self) -> None:
        hold = threading.Event()
        speaking = threading.Event()

        def runner(item):
            return {
                "state": "Completed",
                "result_text": "answer ready",
                "response_text": "answer ready",
                "response_phase": "completed",
                "response_show_answer": True,
                "request_id": item.request_id,
            }

        def waiter(item, cancel_event):
            speaking.set()
            hold.wait(2.0)
            return "done"

        mq = MessageQueue(turn_runner=runner, speech_waiter=waiter, max_pending=4)
        mq.enqueue("hello", execute_allowed=False)
        self.assertTrue(speaking.wait(1.0))
        last = mq.last_outcome()
        self.assertIsNotNone(last)
        self.assertEqual(last["result_text"], "answer ready")
        self.assertTrue(mq.snapshot()["busy"])
        hold.set()
        deadline = time.time() + 2.0
        while time.time() < deadline and mq.snapshot()["busy"]:
            time.sleep(0.01)
        self.assertFalse(mq.snapshot()["busy"])
        mq.shutdown()


if __name__ == "__main__":
    unittest.main()
