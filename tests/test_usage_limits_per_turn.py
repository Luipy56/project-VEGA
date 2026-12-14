"""Per-turn UsageLimits must not accumulate across Conversation turns."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from context.pydantic_ai_backend import (
    PydanticAIConfig,
    _carried_usage_counts,
    _usage_limits_for_turn,
)


class UsageLimitOffsetTests(unittest.TestCase):
    def test_fresh_conversation_uses_configured_budget(self) -> None:
        cfg = PydanticAIConfig(max_requests=6, max_tool_calls=4)
        limits = _usage_limits_for_turn(cfg, None)
        self.assertEqual(limits.request_limit, 6)
        self.assertEqual(limits.tool_calls_limit, 4)

    def test_carried_usage_offsets_limits(self) -> None:
        cfg = PydanticAIConfig(max_requests=6, max_tool_calls=4)
        conv = SimpleNamespace(usage=SimpleNamespace(requests=18, tool_calls=3))
        self.assertEqual(_carried_usage_counts(conv), (18, 3))
        limits = _usage_limits_for_turn(cfg, conv)
        self.assertEqual(limits.request_limit, 24)
        self.assertEqual(limits.tool_calls_limit, 7)


if __name__ == "__main__":
    unittest.main()
