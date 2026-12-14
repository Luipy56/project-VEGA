"""Streaming response-event contract (no live model)."""

from __future__ import annotations

import unittest

from context.response_events import (
    KIND_ACK,
    KIND_TEXT_DELTA,
    KIND_TOOL_COMPLETED,
    KIND_TOOL_STARTED,
    KIND_TURN_CANCELLED,
    KIND_TURN_COMPLETED,
    KIND_TURN_STARTED,
    ResponseEvent,
    begin_stream,
    cheap_acknowledgement,
    get_stream_snapshot,
    publish,
    reset_stream_state,
)


class ResponseEventTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_stream_state()

    def test_text_deltas_accumulate_without_duplication(self) -> None:
        begin_stream(conversation_id="c1", turn_id="t1", epoch=1)
        publish(
            ResponseEvent(KIND_TURN_STARTED, conversation_id="c1", turn_id="t1", epoch=1)
        )
        publish(
            ResponseEvent(
                KIND_TEXT_DELTA,
                conversation_id="c1",
                turn_id="t1",
                epoch=1,
                text="Hel",
            )
        )
        publish(
            ResponseEvent(
                KIND_TEXT_DELTA,
                conversation_id="c1",
                turn_id="t1",
                epoch=1,
                text="lo",
            )
        )
        snap = get_stream_snapshot()
        self.assertEqual(snap["streamed_text"], "Hello")
        self.assertEqual(snap["phase"], "streaming")
        self.assertIsNotNone(snap["ttft_ms"])

    def test_stale_epoch_is_ignored(self) -> None:
        begin_stream(conversation_id="c1", turn_id="t1", epoch=1)
        begin_stream(conversation_id="c2", turn_id="t2", epoch=2)
        ok = publish(
            ResponseEvent(
                KIND_TEXT_DELTA,
                conversation_id="c1",
                turn_id="t1",
                epoch=1,
                text="stale",
            )
        )
        self.assertFalse(ok)
        self.assertNotIn("stale", get_stream_snapshot()["streamed_text"])

    def test_tool_events_do_not_claim_findings(self) -> None:
        begin_stream(conversation_id="c1", turn_id="t1", epoch=1)
        publish(
            ResponseEvent(
                KIND_TOOL_STARTED,
                conversation_id="c1",
                turn_id="t1",
                epoch=1,
                tool="maestro_work",
            )
        )
        publish(
            ResponseEvent(
                KIND_TOOL_COMPLETED,
                conversation_id="c1",
                turn_id="t1",
                epoch=1,
                tool="maestro_work",
                request_id="req_gui_001",
                state="running",
                ok=True,
            )
        )
        snap = get_stream_snapshot()
        self.assertEqual(snap["request_id"], "req_gui_001")
        self.assertEqual(snap["tool_state"], "running")
        self.assertNotIn("finished", (snap.get("streamed_text") or "").casefold())

    def test_new_conversation_discards_late_chunks(self) -> None:
        begin_stream(conversation_id="c1", turn_id="t1", epoch=1)
        publish(
            ResponseEvent(
                KIND_TEXT_DELTA, conversation_id="c1", turn_id="t1", epoch=1, text="A"
            )
        )
        reset_stream_state()
        ok = publish(
            ResponseEvent(
                KIND_TEXT_DELTA, conversation_id="c1", turn_id="t1", epoch=1, text="B"
            )
        )
        self.assertFalse(ok)
        self.assertEqual(get_stream_snapshot()["streamed_text"], "")

    def test_cheap_ack_is_not_a_tool_claim(self) -> None:
        ack = cheap_acknowledgement("Investigate Helio-3")
        self.assertIn("Maestro", ack)
        self.assertNotIn("accepted", ack.casefold())
        self.assertNotIn("running", ack.casefold())

    def test_cheap_ack_does_not_overclaim_maestro(self) -> None:
        self.assertNotIn(
            "Maestro", cheap_acknowledgement("Check the weather tomorrow")
        )
        self.assertNotIn("Maestro", cheap_acknowledgement("Open Safari"))
        self.assertNotIn(
            "Maestro", cheap_acknowledgement("What is a reverse SSH tunnel?")
        )


if __name__ == "__main__":
    unittest.main()
