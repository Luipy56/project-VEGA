"""Extended Voice Request Mode — control phrases, buffer, no Qwen during capture."""

from __future__ import annotations

import time
import unittest
from unittest import mock

from context import ContextConfig, TemporalBuffer
from listen.active_request import ActiveRequestBuffer, _dedupe_overlap
from listen.extended_control import classify_control, is_start_remainder
from listen.manager import AlwaysListenManager


class ControlPhraseTests(unittest.TestCase):
    def test_start_phrases(self) -> None:
        for phrase in (
            "VEGA, escucha esto",
            "Escucha, VEGA",
            "Escúchame, VEGA",
            "vega escucha esto",
            "escucha esto, vega",
            "Jarvis, escucha esto",
            "Escucha, Jarvis",
            "Escúchame, Jarvis",
            "jarvis escucha esto",
            "escucha esto, jarvis",
        ):
            hit = classify_control(phrase, capturing=False)
            self.assertEqual(hit.kind, "start", phrase)

    def test_start_remainder_after_wake_arm(self) -> None:
        self.assertTrue(is_start_remainder("escucha esto"))
        self.assertTrue(is_start_remainder("Escúchame"))
        self.assertTrue(is_start_remainder("escuchame!"))
        self.assertFalse(is_start_remainder("escucha la música"))
        self.assertFalse(is_start_remainder("quién eres"))
        self.assertFalse(is_start_remainder("VEGA, escucha esto"))

    def test_negative_ambient_does_not_start(self) -> None:
        for phrase in (
            "escucha la música",
            "me escucha",
            "VEGA abre chrome",
            "quién eres",
            "VEGA",
            "oye vega escucha la radio",
        ):
            hit = classify_control(phrase, capturing=False)
            self.assertEqual(hit.kind, "none", phrase)

    def test_finish_and_cancel_while_capturing(self) -> None:
        self.assertEqual(
            classify_control("VEGA, he terminado", capturing=True).kind, "finish"
        )
        self.assertEqual(
            classify_control("VEGA, cancela", capturing=True).kind, "cancel"
        )
        self.assertEqual(
            classify_control("VEGA, cancelar", capturing=True).kind, "cancel"
        )
        self.assertEqual(
            classify_control("Jarvis, he terminado", capturing=True).kind, "finish"
        )
        self.assertEqual(
            classify_control("Jarvis, cancela", capturing=True).kind, "cancel"
        )

    def test_finish_trailing_content(self) -> None:
        hit = classify_control(
            "explica el plan completo VEGA, he terminado", capturing=True
        )
        self.assertEqual(hit.kind, "finish")
        self.assertIn("explica el plan", hit.content)

    def test_finish_he_terminado_trail(self) -> None:
        hit = classify_control("última frase he terminado", capturing=True)
        self.assertEqual(hit.kind, "finish")
        self.assertEqual(hit.content, "última frase")

    def test_start_while_capturing_not_appended(self) -> None:
        hit = classify_control("VEGA, escucha esto", capturing=True)
        self.assertEqual(hit.kind, "none")
        self.assertEqual(hit.reason, "start_while_capturing")


class ActiveRequestBufferTests(unittest.TestCase):
    def test_partials_not_in_body(self) -> None:
        buf = ActiveRequestBuffer()
        self.assertTrue(buf.start())
        buf.set_partial("partial only")
        self.assertEqual(buf.snapshot().partial, "partial only")
        self.assertEqual(buf.snapshot().text, "")
        buf.append_final("final one")
        snap = buf.snapshot()
        self.assertEqual(snap.text, "final one")
        self.assertEqual(snap.partial, "")

    def test_overlap_dedupe(self) -> None:
        self.assertEqual(_dedupe_overlap("hola mundo", "mundo bonito"), "hola mundo bonito")
        self.assertEqual(_dedupe_overlap("abc", "abcdef"), "abcdef")
        self.assertEqual(_dedupe_overlap("same", "same"), "same")

    def test_submit_once(self) -> None:
        buf = ActiveRequestBuffer()
        buf.start()
        buf.append_final("hello world")
        first = buf.begin_submit()
        second = buf.begin_submit()
        self.assertEqual(first, "hello world")
        self.assertIsNone(second)

    def test_cancel_blocks_late_submit(self) -> None:
        buf = ActiveRequestBuffer()
        buf.start()
        buf.append_final("discard me")
        self.assertTrue(buf.cancel())
        self.assertIsNone(buf.begin_submit())

    def test_limits_surface_error(self) -> None:
        buf = ActiveRequestBuffer(max_seconds=0.05, max_chars=8000, inactivity_seconds=60)
        buf.start(now=100.0)
        buf.append_final("x", now=100.0)
        reason = buf.check_limits(now=100.1)
        self.assertEqual(reason, "max_duration")
        self.assertEqual(buf.state, "error")
        # Text kept for Send/Cancel
        self.assertEqual(buf.snapshot().text, "x")

    def test_finish_trail_allowed_after_limit_error(self) -> None:
        buf = ActiveRequestBuffer(max_seconds=0.05, max_chars=8000, inactivity_seconds=60)
        buf.start(now=100.0)
        buf.append_final("base", now=100.0)
        self.assertEqual(buf.check_limits(now=100.1), "max_duration")
        self.assertFalse(buf.append_final("ignored growth"))
        self.assertTrue(buf.append_final("cierre", allow_error=True))
        self.assertEqual(buf.begin_submit(), "base cierre")


class ExtendedManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.commands: list[str] = []
        self.qwen_calls: list[str] = []

        def _on_command(cmd: str) -> None:
            self.commands.append(cmd)
            self.qwen_calls.append(cmd)  # stand-in for pipeline entry

        self.cfg = ContextConfig(enabled=True, dedupe_seconds=0.0)
        self.temporal = TemporalBuffer(self.cfg, clock=lambda: 1000.0)
        self.mgr = AlwaysListenManager(
            engine="apple",
            min_chars=2,
            cooldown_seconds=0.0,
            on_command=_on_command,
            context_buffer=self.temporal,
            extended_max_seconds=180.0,
            extended_max_chars=8000,
            extended_inactivity_seconds=45.0,
        )
        self.mgr.enabled = True
        self.mgr.phase = "listening"

    def _final(self, text: str, *, et: str = "final") -> None:
        self.mgr._on_event(
            {"type": et, "text": text, "engine": self.mgr.engine}
        )

    def _wait_commands(self, n: int = 1, timeout: float = 0.5) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if len(self.commands) >= n:
                return
            time.sleep(0.01)

    def test_start_accumulate_finish_submits_once(self) -> None:
        self._final("VEGA, escucha esto")
        self.assertEqual(self.commands, [])
        self.assertEqual(self.mgr.snapshot().extended_state, "capturing")
        self._final("primera frase del plan")
        self._final("segunda frase con pausa")
        self._final("tercera idea")
        self.assertEqual(self.commands, [])
        self.assertEqual(len(self.temporal), 0)  # no dump during capture
        self._final("VEGA, he terminado")
        self._wait_commands(1)
        self.assertEqual(len(self.commands), 1)
        assembled = self.commands[0]
        self.assertIn("primera", assembled)
        self.assertIn("segunda", assembled)
        self.assertIn("tercera", assembled)

    def test_cancel_discards_without_pipeline(self) -> None:
        self._final("Escúchame, VEGA")
        self._final("no envíes esto")
        self._final("VEGA, cancela")
        time.sleep(0.05)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.mgr.snapshot().extended_state, "idle")

    def test_short_command_still_works_when_idle(self) -> None:
        self._final("VEGA, quién eres")
        self._wait_commands(1)
        self.assertEqual(self.commands, ["quién eres"])

    def test_partials_do_not_enter_buffer(self) -> None:
        self._final("VEGA, escucha esto")
        self.mgr._on_event(
            {"type": "partial", "text": "partial noise", "engine": "apple"}
        )
        self.assertEqual(self.mgr.snapshot().extended_partial, "partial noise")
        self.assertEqual(self.mgr.snapshot().extended_text, "")
        self._final("solo final")
        self.assertEqual(self.mgr.snapshot().extended_text, "solo final")

    def test_no_qwen_during_capturing(self) -> None:
        """Zero pipeline (on_command) calls while capturing — mock/logs proxy."""
        with mock.patch.object(self.mgr, "on_command", wraps=self.mgr.on_command) as m:
            self._final("Escucha, VEGA")
            self._final("fragmento uno")
            self._final("fragmento dos")
            time.sleep(0.05)
            m.assert_not_called()
            self.assertEqual(self.qwen_calls, [])

    def test_ui_send_finishes(self) -> None:
        self._final("VEGA, escucha esto")
        self._final("pedido por botón")
        self.assertTrue(self.mgr.extended_finish())
        self._wait_commands(1)
        self.assertEqual(self.commands, ["pedido por botón"])

    def test_disable_cancels_without_submit(self) -> None:
        self._final("VEGA, escucha esto")
        self._final("contenido")
        self.mgr.set_enabled(False)
        time.sleep(0.05)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.mgr.snapshot().extended_state, "idle")

    def test_finish_trail_appends_then_submits(self) -> None:
        self._final("VEGA, escucha esto")
        self._final("contexto previo")
        self._final("cierre local he terminado")
        self._wait_commands(1)
        self.assertEqual(len(self.commands), 1)
        self.assertIn("contexto previo", self.commands[0])
        self.assertIn("cierre local", self.commands[0])

    def test_finish_trail_after_duration_limit(self) -> None:
        self.mgr._extended.max_seconds = 0.01
        self._final("VEGA, escucha esto")
        self._final("base fragment")
        # Force duration limit without waiting on the watch timer.
        self.mgr._extended.check_limits(
            now=(self.mgr._extended.snapshot().started_at or 0.0) + 1.0
        )
        self.assertEqual(self.mgr.snapshot().extended_state, "error")
        self._final("última línea he terminado")
        self._wait_commands(1)
        self.assertEqual(len(self.commands), 1)
        self.assertIn("base fragment", self.commands[0])
        self.assertIn("última línea", self.commands[0])

    def test_apple_split_vega_then_escucha_esto_starts(self) -> None:
        """Wake-arm must not treat 'escucha esto' as a short command."""
        self._final("VEGA")
        self.assertTrue(self.mgr._wake_is_armed())
        self._final("escucha esto")
        time.sleep(0.05)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.mgr.snapshot().extended_state, "capturing")
        self._final("fragmento largo")
        self._final("VEGA, he terminado")
        self._wait_commands(1)
        self.assertEqual(self.commands, ["fragmento largo"])

    def test_unarmed_escucha_esto_does_not_start(self) -> None:
        self._final("escucha esto")
        time.sleep(0.05)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.mgr.snapshot().extended_state, "idle")

    def test_whisper_finals_accumulate_without_partials(self) -> None:
        self.mgr.engine = "whisper"
        self._final("Escucha, VEGA")
        self._final("solo finales whisper")
        self._final("segunda final")
        self.assertEqual(self.commands, [])
        self.assertEqual(
            self.mgr.snapshot().extended_text,
            "solo finales whisper segunda final",
        )
        self._final("VEGA, he terminado")
        self._wait_commands(1)
        self.assertIn("solo finales whisper", self.commands[0])
        self.assertIn("segunda final", self.commands[0])


if __name__ == "__main__":
    unittest.main()
