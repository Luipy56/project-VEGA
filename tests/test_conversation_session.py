"""RAM conversation lifecycle + compaction (no live model)."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from context.conversation_session import (
    SessionConfig,
    _cut_preserving_tool_pairs,
    begin_turn,
    finish_turn,
    maybe_compact,
    new_conversation,
    reset_session_for_tests,
)
from context.buffer import ContextConfig, TemporalBuffer
from context.pydantic_ai_backend import ledger_for, reset_pydantic_ai_session


class _ToolPart:
    pass


def _user(text: str) -> SimpleNamespace:
    return SimpleNamespace(kind="user", parts=[text], text=text)


def _tool_pair(n: int) -> tuple[SimpleNamespace, SimpleNamespace]:
    call = SimpleNamespace(kind="tool-call", parts=[_ToolPart()], n=n)
    result = SimpleNamespace(kind="tool-result", parts=[_ToolPart()], n=n)
    return call, result


class CutTests(unittest.TestCase):
    def test_does_not_split_tool_pair(self) -> None:
        u = _user("hi")
        c, r = _tool_pair(1)
        tail = _user("later")
        msgs = [u, c, r, tail]
        kept = _cut_preserving_tool_pairs(msgs, 2)
        if r in kept:
            self.assertIn(c, kept)

    def test_keeps_pair_together_when_cut_lands_on_result(self) -> None:
        msgs = [_user("a"), *_tool_pair(1), _user("b")]
        kept = _cut_preserving_tool_pairs(msgs, 2)
        kinds = [m.kind for m in kept]
        if "tool-result" in kinds and "tool-call" in kinds:
            self.assertLess(kinds.index("tool-call"), kinds.index("tool-result"))
        if "tool-result" in kinds and "tool-call" not in kinds:
            self.fail("tool result kept without call")


class SessionTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_session_for_tests()
        reset_pydantic_ai_session()

    def test_one_session_and_new_conversation_increments_epoch(self) -> None:
        from context.conversation_session import ensure_conversation, get_session

        a = ensure_conversation()
        cid1 = a.conversation_id
        epoch1 = a.epoch
        cid2 = new_conversation(reason="test")
        self.assertNotEqual(cid1, cid2)
        self.assertEqual(get_session().epoch, epoch1 + 1)

    def test_stale_turn_is_discarded(self) -> None:
        from context.conversation_session import ensure_conversation

        ensure_conversation()
        epoch = begin_turn()
        new_conversation(reason="mid_turn")
        self.assertFalse(finish_turn(epoch=epoch, ok=True))

    def test_error_does_not_wipe_history(self) -> None:
        from context.conversation_session import commit_conversation, ensure_conversation, get_session

        sess = ensure_conversation()
        conv = SimpleNamespace(messages=[_user("keep me")], conversation_id=sess.conversation_id)
        epoch = begin_turn()
        commit_conversation(conv, sess.conversation_id, epoch=epoch)
        finish_turn(epoch=epoch, ok=False)
        self.assertEqual(len(get_session().conversation.messages), 1)

    def test_ledger_survives_compaction(self) -> None:
        from context.conversation_session import ensure_conversation

        sess = ensure_conversation()
        ledger = ledger_for(sess.conversation_id)
        ledger.remember_payload(
            '{"ok": true, "request_id": "req_test_084"}'
        )
        blob = "x" * 4000
        msgs = [_user(blob) for _ in range(12)]
        c, r = _tool_pair(1)
        msgs[4:4] = [c, r]
        conv = SimpleNamespace(messages=msgs, conversation_id=sess.conversation_id)
        cfg = SessionConfig(num_ctx=200, compact_high=0.5, compact_low=0.3, keep_recent_turns=2)
        out = maybe_compact(conv, cfg=cfg, summarizer=lambda t: "older turns summarized")
        self.assertLess(len(out.messages), len(msgs))
        kinds = [getattr(m, "kind", "") for m in out.messages]
        if "tool-result" in kinds:
            self.assertIn("tool-call", kinds)
        self.assertEqual(ledger.last_request_id(), "req_test_084")

    def test_protects_tool_run_with_request_id(self) -> None:
        blob = "y" * 4000
        msgs = [_user(blob) for _ in range(10)]
        call = SimpleNamespace(kind="tool-call", parts=[_ToolPart()])
        result = SimpleNamespace(
            kind="tool-result",
            parts=[_ToolPart()],
            payload='{"request_id": "req_keep_001"}',
        )
        msgs[1:1] = [call, result]
        conv = SimpleNamespace(messages=msgs, conversation_id="c")
        cfg = SessionConfig(
            num_ctx=200, compact_high=0.5, compact_low=0.3, keep_recent_turns=2
        )
        out = maybe_compact(
            conv,
            cfg=cfg,
            summarizer=lambda t: "older",
            protect_ids=["req_keep_001"],
        )
        joined = "".join(str(getattr(m, "payload", "")) + str(m) for m in out.messages)
        self.assertIn("req_keep_001", joined)

    def test_new_conversation_does_not_clear_voice_buffer(self) -> None:
        buf = TemporalBuffer(ContextConfig(enabled=True, retention_seconds=1800))
        buf.append("voice fragment stays", engine="always_listen")
        self.assertGreaterEqual(len(buf), 1)
        new_conversation(reason="test")
        self.assertGreaterEqual(len(buf), 1)

    def test_compaction_failure_keeps_history(self) -> None:
        msgs = [_user("keep " + ("z" * 800)) for _ in range(10)]
        conv = SimpleNamespace(messages=list(msgs), conversation_id="c")
        cfg = SessionConfig(num_ctx=80, compact_high=0.4, compact_low=0.2, keep_recent_turns=2)

        def boom(_text: str) -> str:
            raise RuntimeError("summarizer down")

        out = maybe_compact(conv, cfg=cfg, summarizer=boom)
        from context.conversation_session import get_session
        self.assertLess(len(out.messages), len(msgs))
        self.assertIn("keep", get_session().summary)


if __name__ == "__main__":
    unittest.main()
