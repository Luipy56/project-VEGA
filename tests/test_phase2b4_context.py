"""Phase 2B.4 offline context provenance and conversation integrity."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
CORE = ROOT / "experiments" / "phase2b" / "vega_core"
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))

from assemble import assemble_ollama_messages  # noqa: E402
from context.buffer import ContextConfig, TemporalBuffer  # noqa: E402
from context.vega_core_backend import (  # noqa: E402
    _sync_history_to_delivery,
    ambient_source_allowed,
)
from core import VegaCore  # noqa: E402
from memory import MemoryBundle  # noqa: E402

PROMPT = (CORE / "prompts" / "system.txt").read_text(encoding="utf-8")

# Representative 13-turn UAT requests from core-exp-20261218-181219.
UAT_DIRECT = [
    "Qué tal, system preparado",
    "Esto será una prueba",
    "Qué?",
    "A vale! Esa respuesta tiene más sentido.",
    "Mi color favorito es el rojo",
    "cuáles son mis dos preferencias",
    "muestra la palabra nébula sin pronunciar la",
    "Qué significa noche",
    "Please, Explain, To Me, Dock, Compose inocentes",
    "Sorry, i was meant to say: Docker Compose",
    "Puedes explicarmelo con más detalle?",
    "Explicamelo con más detalle",
    "Cual era mi color y mi número favorito?",
]


def _fixed(payload: dict):
    raw = json.dumps(payload)

    def provider(messages, meta):
        return raw

    return provider


class PromptContractTests(unittest.TestCase):
    def test_prompt_is_the_verbatim_simplified_resource(self) -> None:
        self.assertTrue(PROMPT.startswith("You are VEGA, a local operational AI assistant."))
        self.assertIn("speech: Default spoken and displayed response.", PROMPT)
        self.assertIn("Return {} for intentional silence.", PROMPT)
        self.assertIn("Keep spoken output entirely in English", PROMPT)
        self.assertIn("Respect chronological corrections.", PROMPT)
        self.assertIn("Use system_status for requested live Mac information.", PROMPT)
        self.assertIn("Omit display when speech is sufficient.", PROMPT)
        self.assertNotIn("PERSONALITY", PROMPT)
        self.assertNotIn("A greeting is not filler.", PROMPT)
        self.assertNotIn("If essential information is missing", PROMPT)
        self.assertLess(len(PROMPT), 1561)


class ProvenanceTests(unittest.TestCase):
    def test_direct_sources_are_excluded_by_metadata(self) -> None:
        buf = TemporalBuffer(ContextConfig(enabled=True, retention_seconds=1800))
        ambient = buf.append(
            "mi número favorito es el 27",
            engine="apple",
            source="ambient",
            utterance_id="amb-27",
        )
        direct = buf.append(
            "Mi color favorito es el rojo",
            engine="apple",
            source="direct",
            utterance_id="cmd-color",
        )
        typed = buf.append(
            "typed command",
            engine="typed",
            source="typed",
            utterance_id="typed-1",
        )
        self.assertTrue(ambient_source_allowed(ambient, current_utterance_id="now"))
        self.assertFalse(ambient_source_allowed(direct, current_utterance_id="now"))
        self.assertFalse(ambient_source_allowed(typed, current_utterance_id="now"))
        self.assertFalse(ambient_source_allowed(ambient, current_utterance_id="amb-27"))

    def test_thirteen_turn_fixture_keeps_ambient_number_and_drops_commands(self) -> None:
        buf = TemporalBuffer(ContextConfig(enabled=True, retention_seconds=1800))
        buf.append(
            "mi número favorito es el 27",
            engine="apple",
            source="ambient",
            utterance_id="amb-27",
        )
        memory = MemoryBundle()
        packed_ambient = []
        for i, request in enumerate(UAT_DIRECT, start=1):
            # Direct command is conversation, not ambient.
            for frag in buf.list():
                if ambient_source_allowed(frag, current_utterance_id=f"cmd-{i}"):
                    memory.ambient.append(frag.text)
                    packed_ambient.append(frag.text)
            memory.conversation.add_user(request)
            memory.conversation.add_assistant(speech="OK.", display=None)
            ambient_text = memory.ambient.pack_recent()
            messages, _meta = assemble_ollama_messages(
                memory,
                user_text=request,
                system_prompt=PROMPT,
            )
            user_msg = messages[-1]["content"]
            self.assertEqual(user_msg.count(request), 1)
            self.assertIn("mi número favorito es el 27", ambient_text)
            for prior in UAT_DIRECT[: i - 1]:
                self.assertNotIn(prior, ambient_text)
            history = [m["content"] for m in memory.conversation.messages]
            self.assertEqual(history.count(request), 1)
            memory.ambient.clear()
        self.assertTrue(packed_ambient)
        self.assertTrue(all(x == "mi número favorito es el 27" for x in packed_ambient))


class ConversationIntegrityTests(unittest.TestCase):
    def test_operational_failure_does_not_enter_dialogue(self) -> None:
        core = VegaCore(execute_allowed=False)
        res = core.turn(
            "Puedes explicarmelo con más detalle?",
            provider=_fixed(
                {
                    "speech": "Done.",
                    "actions": [{"operation": "system_status"}],
                }
            ),
        )
        self.assertFalse(res.ok)
        hist = "\n".join(m["content"] for m in core.memory.conversation.messages)
        self.assertNotIn("operation_failure", hist)
        self.assertNotIn("Done.", hist)
        self.assertTrue(core.memory.ops.last_results)
        _sync_history_to_delivery(
            core,
            delivered_speech=None,
            delivered_display=None,
            user_facing="Operation not executed (execute_not_allowed).",
            silent=True,
            failed=True,
        )
        delivered = core.memory.conversation.messages[-1]
        self.assertEqual(delivered["role"], "user")
        hist = "\n".join(m["content"] for m in core.memory.conversation.messages)
        self.assertNotIn("Operation not executed", hist)
        self.assertNotIn("[operation_failure]", hist)

    def test_silent_and_display_only_paths(self) -> None:
        silent_core = VegaCore()
        silent = silent_core.turn("say nothing", provider=_fixed({}))
        self.assertTrue(silent.ok)
        self.assertTrue(silent.silent)
        _sync_history_to_delivery(
            silent_core,
            delivered_speech=None,
            delivered_display=None,
            user_facing="",
            silent=True,
            failed=False,
        )
        self.assertEqual(
            silent_core.memory.conversation.messages[-1]["content"],
            "[silent_turn]",
        )

        display_core = VegaCore()
        shown = display_core.turn(
            "muestra la palabra nebula sin pronunciarla",
            provider=_fixed({"display": "NEBULA"}),
        )
        self.assertTrue(shown.ok)
        self.assertIsNone(shown.speech)
        self.assertEqual(shown.display, "NEBULA")
        _sync_history_to_delivery(
            display_core,
            delivered_speech=None,
            delivered_display="NEBULA",
            user_facing="NEBULA",
            silent=False,
            failed=False,
        )
        self.assertEqual(display_core.memory.conversation.messages[-1]["content"], "NEBULA")

    def test_history_stores_delivered_speech_not_a_shorter_display(self) -> None:
        core = VegaCore()
        res = core.turn(
            "Qué significa noche",
            provider=_fixed({"speech": "Night means night.", "display": "Night"}),
        )
        self.assertTrue(res.ok)
        _sync_history_to_delivery(
            core,
            delivered_speech="Night means night.",
            delivered_display="Night",
            user_facing="Night",
            silent=False,
            failed=False,
        )
        self.assertEqual(
            core.memory.conversation.messages[-1]["content"],
            "Night means night.",
        )


if __name__ == "__main__":
    unittest.main()
