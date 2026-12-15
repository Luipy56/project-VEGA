#!/usr/bin/env python3
"""Action-intent routing safety for VEGA 0.0.117."""

from __future__ import annotations

import unittest

from guards import action_intent_reject_reason, lexical_reject_reason


class ActionIntentPolicyTests(unittest.TestCase):
    def test_questions_about_terminal_are_rejected(self) -> None:
        cases = [
            "Would you like access to my terminal?",
            "What could you do with terminal access?",
            "¿Quieres que te dé acceso al terminal?",
            "Do you want me to give you Terminal access?",
            "Could you use the terminal if I allowed it?",
        ]
        for text in cases:
            with self.subTest(text=text):
                reason = lexical_reject_reason(text)
                self.assertIsNotNone(reason, msg=text)
                self.assertIn("Lexical guard", reason or "")

    def test_explicit_commands_still_pass(self) -> None:
        cases = [
            "Open Terminal.",
            "Abre Terminal.",
            "Bring up Terminal",
            "Show me the Terminal app",
            "Open Chrome",
            "Abre Chrome",
            "Mute",
            "Turn up the volume",
        ]
        for text in cases:
            with self.subTest(text=text):
                self.assertIsNone(action_intent_reject_reason(text), msg=text)
                # May still hit other lexical guards (unsupported apps etc.);
                # for these supported commands, full lexical should be clean.
                self.assertIsNone(lexical_reject_reason(text), msg=text)

    def test_soft_desire_without_imperative_rejected(self) -> None:
        self.assertIsNotNone(lexical_reject_reason("I need Terminal"))
        self.assertIsNotNone(lexical_reject_reason("Quiero Terminal"))


if __name__ == "__main__":
    unittest.main()
