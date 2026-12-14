"""Streaming reliability: reconstruction helpers, ack, cancel, stale epoch."""

from __future__ import annotations

import threading
import unittest
from types import SimpleNamespace

from context.pydantic_ai_backend import (
    _cancel_requested,
    _text_chunk_from_stream_event,
)
from context.response_events import (
    KIND_TEXT_DELTA,
    ResponseEvent,
    begin_stream,
    cheap_acknowledgement,
    get_stream_snapshot,
    publish,
    reset_stream_state,
)


class AckTests(unittest.TestCase):
    def test_maestro_ack_only_for_delegation_cues(self) -> None:
        self.assertIn("Maestro", cheap_acknowledgement("Investigate Helio-3"))
        self.assertIn(
            "Maestro", cheap_acknowledgement("What is happening with RTF.de?")
        )
        self.assertNotIn(
            "Maestro", cheap_acknowledgement("Check the weather tomorrow").casefold()
        )
        self.assertNotIn(
            "Maestro", cheap_acknowledgement("What is a reverse SSH tunnel?").casefold()
        )
        self.assertNotIn("Maestro", cheap_acknowledgement("Open Safari").casefold())


class ChunkTests(unittest.TestCase):
    def test_part_start_text_is_visible_chunk(self) -> None:
        part = SimpleNamespace(content="Hello", part_kind="text")
        event = SimpleNamespace(part=part)
        # Duck-type as PartStartEvent via helper's isinstance - need real types.
        from pydantic_ai.messages import PartStartEvent, TextPart

        ev = PartStartEvent(index=0, part=TextPart(content="Hello"))
        self.assertEqual(_text_chunk_from_stream_event(ev), "Hello")

    def test_thinking_deltas_are_ignored(self) -> None:
        from pydantic_ai.messages import PartDeltaEvent, ThinkingPartDelta

        ev = PartDeltaEvent(index=0, delta=ThinkingPartDelta(content_delta=" secret"))
        self.assertEqual(_text_chunk_from_stream_event(ev), "")


class CancelHelperTests(unittest.TestCase):
    def test_cancel_event_and_callable(self) -> None:
        ev = threading.Event()
        self.assertFalse(_cancel_requested(ev))
        ev.set()
        self.assertTrue(_cancel_requested(ev))
        self.assertTrue(_cancel_requested(lambda: True))
        self.assertFalse(_cancel_requested(lambda: False))


class StaleEpochTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_stream_state()

    def test_late_delta_after_reset_is_ignored(self) -> None:
        begin_stream(conversation_id="c1", turn_id="t1", epoch=3)
        publish(
            ResponseEvent(
                KIND_TEXT_DELTA, conversation_id="c1", turn_id="t1", epoch=3, text="A"
            )
        )
        reset_stream_state()
        ok = publish(
            ResponseEvent(
                KIND_TEXT_DELTA, conversation_id="c1", turn_id="t1", epoch=3, text="LATE"
            )
        )
        self.assertFalse(ok)
        self.assertEqual(get_stream_snapshot()["streamed_text"], "")


if __name__ == "__main__":
    unittest.main()
