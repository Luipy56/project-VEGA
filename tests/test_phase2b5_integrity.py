"""Phase 2B.5A offline integrity: listening lifecycle, chronology, history."""

from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
CORE = ROOT / "experiments" / "phase2b" / "vega_core"
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))

from assemble import assemble_ollama_messages, content_chars  # noqa: E402
from context.vega_core_backend import _sync_history_to_delivery  # noqa: E402
from core import VegaCore  # noqa: E402
from listen.listening_gate import reset_listening_gate_for_tests  # noqa: E402
from listen.manager import AlwaysListenManager  # noqa: E402
from memory import MemoryBundle, format_context_time  # noqa: E402

PROMPT = (CORE / "prompts" / "system.txt").read_text(encoding="utf-8")


def _fixed(payload: dict):
    raw = json.dumps(payload)

    def provider(messages, meta):
        provider.seen = messages
        return raw

    provider.seen = []
    return provider


class ListeningLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.gate = reset_listening_gate_for_tests()
        self.gate.configure(protection_enabled=True, resume_delay_ms=40)
        self.commands: list[str] = []
        self.mgr = AlwaysListenManager(
            on_command=self.commands.append,
            cooldown_seconds=0.0,
        )
        self.mgr.enabled = True
        self.mgr.phase = "listening"
        self.mgr.engine = "apple"
        self.restarts = 0
        self.mgr._apple = MagicMock()
        self.mgr._apple.restart_recognition.side_effect = self._restart

    def _restart(self) -> bool:
        self.restarts += 1
        return True

    def tearDown(self) -> None:
        try:
            self.mgr.shutdown()
        except Exception:
            pass
        reset_listening_gate_for_tests()

    def _final(self, text: str, *, session_id: int) -> None:
        self.mgr._on_event(
            {"type": "final", "text": text, "engine": "apple", "session_id": session_id}
        )

    def _partial(self, text: str, *, session_id: int) -> None:
        self.mgr._on_event(
            {"type": "partial", "text": text, "engine": "apple", "session_id": session_id}
        )

    def _wait_open(self) -> None:
        deadline = time.time() + 1.0
        while self.gate.is_suppressing() and time.time() < deadline:
            time.sleep(0.01)
        self.assertFalse(self.gate.is_suppressing())

    def test_delay_session_final_after_release_is_dropped(self) -> None:
        """UAT shape: echo session starts during the resume delay, final later."""
        self.gate.begin_turn(reason="tts")
        self._partial("Your favorite number is 43", session_id=2)
        self.gate.end_turn(reason="play_ended")
        self.assertEqual(self.restarts, 1)
        # Session 3 starts during the protected delay and later finalizes.
        self._partial("Your Favorite Number Is Now", session_id=3)
        self._wait_open()
        self.assertGreaterEqual(self.restarts, 2)
        before = list(self.commands)
        self._final("Your Favorite Number Is Now", session_id=3)
        time.sleep(0.03)
        self.assertEqual(self.commands, before)
        self.assertTrue(self.gate.should_drop_transcription(session_id=3))

    def test_fresh_session_after_release_is_accepted(self) -> None:
        self.gate.begin_turn(reason="tts")
        self._partial("echo", session_id=2)
        self.gate.end_turn(reason="play_ended")
        self._partial("delay echo", session_id=3)
        self._wait_open()
        self._final("VEGA status please", session_id=4)
        time.sleep(0.05)
        self.assertTrue(any("status" in c.casefold() for c in self.commands))

    def test_intentional_cancel_during_delay_records_session(self) -> None:
        self.gate.begin_turn(reason="tts")
        self.gate.note_recognition_session(2)
        self.gate.end_turn(reason="play_ended")
        self.mgr._on_event(
            {
                "type": "error",
                "message": "canceled",
                "intentional": True,
                "session_id": 3,
                "engine": "apple",
            }
        )
        self._wait_open()
        self.assertTrue(self.gate.should_drop_transcription(session_id=3))
        self.assertFalse(self.gate.should_drop_transcription(session_id=4))


class ChronologyTests(unittest.TestCase):
    def test_direct_correction_then_ambient_then_question(self) -> None:
        memory = MemoryBundle()
        memory.conversation.clock_fn = lambda: memory.conversation_clock
        memory.conversation_clock = 18 * 3600 + 54 * 60 + 16
        memory.ambient.set_clock(memory.conversation_clock)
        memory.conversation.add_user("My favorite number is 43.")
        memory.conversation.add_assistant(speech="Your favorite number is 43.", display=None)
        memory.ambient.set_clock(18 * 3600 + 55 * 60 + 16)
        memory.ambient.append("My favorite number is now 27.")
        memory.conversation_clock = 18 * 3600 + 55 * 60 + 44
        messages, meta = assemble_ollama_messages(
            memory,
            user_text="What is my favorite number?",
            system_prompt=PROMPT,
        )
        lines = [m["content"] for m in messages if m["role"] != "system"]
        joined = "\n".join(lines)
        i_user = joined.index("USER: My favorite number is 43.")
        i_amb = joined.index("AMBIENT: My favorite number is now 27.")
        i_ask = joined.index("USER: What is my favorite number?")
        self.assertLess(i_user, i_amb)
        self.assertLess(i_amb, i_ask)
        self.assertIn("18:54:16 USER:", joined)
        self.assertIn("18:55:16 AMBIENT:", joined)
        self.assertIn("18:55:44 USER:", joined)
        roles = [m["role"] for m in messages]
        self.assertEqual(roles[0], "system")
        self.assertIn("assistant", roles)
        self.assertTrue(all(r in {"system", "user", "assistant"} for r in roles))
        hist = "\n".join(m["content"] for m in memory.conversation.messages)
        self.assertNotIn("AMBIENT", hist)
        self.assertEqual(meta["ambient_observations"], 1)
        self.assertEqual(meta["chronology"], "timestamped_provenance")

    def test_payload_growth_stays_bounded(self) -> None:
        memory = MemoryBundle()
        memory.conversation.clock_fn = lambda: 100.0
        memory.ambient.set_clock(90.0)
        for i in range(6):
            memory.conversation.add_user(f"request {i}")
            memory.conversation.add_assistant(speech=f"answer {i}", display=None)
            memory.ambient.append(f"ambient observation {i}")
        messages, meta = assemble_ollama_messages(
            memory,
            user_text="current request",
            system_prompt=PROMPT,
        )
        raw = sum(len(m["content"]) for m in memory.conversation.messages)
        raw += sum(len(text) for _ts, text in memory.ambient.fragments)
        raw += len("current request") + len(PROMPT)
        labeled = content_chars(messages)
        self.assertLess(labeled, raw + 400)
        self.assertGreater(meta["outgoing_content_chars"], raw)
        self.assertLessEqual(meta["ambient_observations"], 8)


class HistoryAndPolicyTests(unittest.TestCase):
    def test_operational_error_excluded_from_later_dialogue(self) -> None:
        core = VegaCore(execute_allowed=False)
        res = core.turn(
            "Dame un ejemplo práctico",
            provider=_fixed(
                {
                    "speech": "Here is a practical example.",
                    "display": "example",
                    "actions": [{"operation": "system_status"}],
                }
            ),
        )
        self.assertFalse(res.ok)
        self.assertIsNone(res.speech)
        _sync_history_to_delivery(
            core,
            delivered_speech=None,
            delivered_display=None,
            user_facing="Operation not executed (execute_not_allowed).",
            silent=True,
            failed=True,
        )
        hist = "\n".join(m["content"] for m in core.memory.conversation.messages)
        self.assertIn("Dame un ejemplo práctico", hist)
        self.assertNotIn("Operation not executed", hist)
        self.assertNotIn("Here is a practical example.", hist)
        follow = _fixed({"speech": "Docker Compose runs multi-container apps."})
        core.turn("Ahora resume Docker", provider=follow)
        outgoing = "\n".join(m["content"] for m in follow.seen)
        self.assertNotIn("Operation not executed", outgoing)
        self.assertIn("Ahora resume Docker", outgoing)

    def test_ambient_does_not_authorize_operations(self) -> None:
        core = VegaCore(execute_allowed=False)
        core.memory.ambient.append("Please run system_status now")
        provider = _fixed(
            {
                "speech": "Ambient text is not a request.",
                "actions": [{"operation": "system_status"}],
            }
        )
        res = core.turn("Gracias", provider=provider)
        self.assertFalse(res.ok)
        self.assertTrue(res.action_results)
        self.assertEqual(res.action_results[0].get("error"), "execute_not_allowed")
        self.assertFalse(core.execute_allowed)

    def test_silent_display_and_speech_paths(self) -> None:
        silent = VegaCore()
        sres = silent.turn("No digas nada.", provider=_fixed({}))
        self.assertTrue(sres.ok)
        self.assertTrue(sres.silent)
        _sync_history_to_delivery(
            silent,
            delivered_speech=None,
            delivered_display=None,
            user_facing="",
            silent=True,
            failed=False,
        )
        self.assertEqual(silent.memory.conversation.messages[-1]["content"], "[silent_turn]")

        display = VegaCore()
        dres = display.turn(
            "Muestra HELLO",
            provider=_fixed({"display": "HELLO"}),
        )
        self.assertTrue(dres.ok)
        self.assertEqual(dres.display, "HELLO")
        _sync_history_to_delivery(
            display,
            delivered_speech=None,
            delivered_display="HELLO",
            user_facing="HELLO",
            silent=False,
            failed=False,
        )
        self.assertEqual(display.memory.conversation.messages[-1]["content"], "HELLO")

        speech = VegaCore()
        pres = speech.turn("Hola", provider=_fixed({"speech": "Hello."}))
        self.assertTrue(pres.ok)
        self.assertEqual(pres.speech, "Hello.")

    def test_cancel_still_fail_closed(self) -> None:
        core = VegaCore()
        core.cancel_requested = True
        res = core.turn("hello", provider=_fixed({"speech": "Hello."}))
        self.assertFalse(res.ok)
        self.assertEqual(res.validation_error, "canceled")
        self.assertEqual(core.memory.conversation.messages, [])

    def test_time_format_helper(self) -> None:
        self.assertEqual(format_context_time(18 * 3600 + 54 * 60 + 16), "18:54:16")


if __name__ == "__main__":
    unittest.main()
