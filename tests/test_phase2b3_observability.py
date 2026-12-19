"""Phase 2B.3 offline observability and conversation reconstruction."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
CORE = ROOT / "context" / "vega_core"

from context import core_run_diag  # noqa: E402
from listen import logging_util  # noqa: E402
from context.vega_core.ollama_client import parse_chat_response  # noqa: E402


class Phase2B3ObservabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.log_dir = Path(self._tmpdir.name)
        self.env = mock.patch.dict(
            os.environ,
            {
                "VEGA_LOG_DIR": str(self.log_dir),
                "VEGA_LOG_TRANSCRIPTS": "1",
                "VEGA_CORE_DIAG": "1",
                "VEGA_RUN_ID": "core-exp-test-2b3",
                "VEGA_TEST_MODE": "1",
                "VEGA_AGENT_BACKEND": "vega_core",
            },
            clear=False,
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        core_run_diag.reset_for_tests()
        logging_util._run_id = "core-exp-test-2b3"

    def test_production_diag_disabled_by_default(self) -> None:
        with mock.patch.dict(os.environ, {"VEGA_CORE_DIAG": ""}, clear=False):
            os.environ.pop("VEGA_CORE_DIAG", None)
            self.assertFalse(core_run_diag.core_diag_enabled())
            from context.vega_core_backend import _diag_enabled

            self.assertFalse(_diag_enabled())
        run_sh = (ROOT / "run.sh").read_text(encoding="utf-8")
        self.assertIn('VEGA_CORE_DIAG="${VEGA_CORE_DIAG:-0}"', run_sh)
        self.assertIn('VEGA_LOG_TRANSCRIPTS="${VEGA_LOG_TRANSCRIPTS:-0}"', run_sh)
        launcher = (ROOT / "scripts" / "launch_vega_core_experimental.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn("./run.sh", launcher)
        self.assertNotIn("VEGA_CORE_DIAG:-1", launcher)

    def test_parse_keeps_provider_durations_without_inventing(self) -> None:
        parsed = parse_chat_response(
            {
                "message": {"content": '{"speech":"Hi"}'},
                "prompt_eval_count": 10,
                "eval_count": 4,
                "prompt_eval_duration": 2_000_000_000,
                "eval_duration": 1_000_000_000,
                "load_duration": 5,
                "total_duration": 3_000_000_000,
            }
        )
        usage = parsed["usage"]
        self.assertEqual(usage["prompt_eval_count"], 10)
        self.assertEqual(usage["eval_duration"], 1_000_000_000)
        self.assertEqual(parsed["raw_content"], '{"speech":"Hi"}')
        missing = parse_chat_response({"message": {"content": "{}"}})
        self.assertIsNone(missing["usage"]["prompt_eval_count"])
        self.assertNotIn("prompt_eval_duration", missing["usage"])
        perf = core_run_diag.performance_from_usage(usage, num_ctx=100, estimated_tokens=12)
        self.assertEqual(perf["prompt_tok_per_s"], 5.0)
        self.assertEqual(perf["eval_tok_per_s"], 4.0)
        self.assertAlmostEqual(perf["context_utilization"], 0.1)

    def test_play_utterance_records_qwen3_path(self) -> None:
        from context.tts_qwen3 import Qwen3TtsBackend

        be = Qwen3TtsBackend.__new__(Qwen3TtsBackend)
        be.last_path = "none"
        be.last_error = None
        wav = self.log_dir / "clip.wav"
        wav.write_bytes(b"RIFF")
        be._play_wav = lambda path, cancel_event=None: True  # type: ignore[method-assign]
        be._emit_speech_phase = lambda name: None  # type: ignore[method-assign]
        ok = Qwen3TtsBackend.play_utterance(be, wav)
        self.assertTrue(ok)
        self.assertEqual(be.last_path, "qwen3_en")

    def test_session_reconstructs_from_export(self) -> None:
        events = [
            ("ambient", "room noise about weather", {"source": "voice", "engine": "apple"}),
            ("stt_final", "VEGA what is nebula", {"source": "voice", "engine": "apple"}),
            ("wake", "what is nebula", {"wake": "VEGA", "command": "what is nebula"}),
            ("typed", "show the word nebula", {"source": "typed"}),
            ("request", "what is nebula", {"source": "voice", "engine": "apple"}),
            ("laya", "general_chat", {"intent": "general_chat", "route": "llm"}),
            ("speech", "Nebula is a cloud of gas.", {}),
            ("display", "Nebula", {"different_from_speech": True}),
            ("request", "show the word nebula", {"source": "typed"}),
            ("display", "NEBULA", {"display_only": True}),
            ("request", "say nothing", {"source": "typed"}),
            ("silent", "", {}),
            ("request", "run status", {"source": "typed"}),
            ("rejected", "Operation not executed (execute_not_allowed).", {}),
            ("request", "cancel this", {"source": "typed"}),
            ("canceled", "canceled", {}),
        ]
        for kind, text, extra in events:
            logging_util.log_conversation_event(kind, text, **extra)

        core_run_diag.ensure_snapshots(
            system_prompt="SYSTEM PROMPT FULL",
            schema={"type": "object", "title": "full"},
            schema_only={"type": "object", "title": "response"},
            inference_options={"think": False, "temperature": 0.0},
        )
        core_run_diag.write_turn(
            {
                "turn_id": "t1",
                "turn_index": 1,
                "request_id": "r1",
                "original_input": "VEGA what is nebula",
                "cleaned_request": "what is nebula",
                "raw_model_content": '{"speech":"Nebula is a cloud of gas.","display":"Nebula"}',
                "speech": "Nebula is a cloud of gas.",
                "display": "Nebula",
                "gui_text": "Nebula",
                "tts_text": "Nebula is a cloud of gas.",
                "performance": {"prompt_eval_count": 10, "eval_count": 4},
            }
        )
        # Foreign run must not enter this export.
        foreign = self.log_dir / "core_diag" / "turn-foreign.json"
        foreign.write_text(
            json.dumps({"run_id": "other-run", "turn_id": "foreign"}) + "\n",
            encoding="utf-8",
        )
        day = logging_util.day_dir()
        (day / "app.jsonl").write_text(
            json.dumps({"run_id": "core-exp-test-2b3", "event": "app.start"})
            + "\n"
            + json.dumps({"run_id": "other-run", "event": "app.old"})
            + "\n",
            encoding="utf-8",
        )
        (day / "voice.jsonl").write_text(
            json.dumps({"run_id": "core-exp-test-2b3", "event": "wake.evaluated"}) + "\n",
            encoding="utf-8",
        )
        (day / "ui.jsonl").write_text(
            json.dumps({"run_id": "core-exp-test-2b3", "event": "submit.done"}) + "\n",
            encoding="utf-8",
        )
        (day / "agent.jsonl").write_text(
            json.dumps({"run_id": "core-exp-test-2b3", "event": "agent.turn"}) + "\n",
            encoding="utf-8",
        )
        (day / "listener.log").write_text("listener ready\n", encoding="utf-8")

        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "export_vega_core_run", ROOT / "scripts" / "export_vega_core_run.py"
        )
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)
        export_run = mod.export_run

        zpath = self.log_dir / "export.zip"
        export_run(
            run_id="core-exp-test-2b3",
            run_dir=self.log_dir,
            dest_zip=zpath,
        )
        extract = self.log_dir / "unz"
        extract.mkdir()
        with zipfile.ZipFile(zpath) as zf:
            names = set(zf.namelist())
            zf.extractall(extract)
        for required in (
            "conversation.txt",
            "conversation.jsonl",
            "app.jsonl",
            "agent.jsonl",
            "voice.jsonl",
            "ui.jsonl",
            "listener.log",
            "run_manifest.json",
            "performance_summary.json",
            "system_prompt.txt",
            "schema.json",
        ):
            self.assertIn(required, names)
        self.assertTrue(any(n.startswith("core_diag/") for n in names))
        plain = (extract / "conversation.txt").read_text(encoding="utf-8")
        for needle in (
            "AMBIENT",
            "STT",
            "TYPED",
            "WAKE",
            "REQUEST",
            "LAYA",
            "VEGA speech",
            "VEGA display",
            "SILENT",
            "REJECTED",
            "CANCELED",
            "room noise about weather",
            "show the word nebula",
        ):
            self.assertIn(needle, plain)
        jsonl = (extract / "conversation.jsonl").read_text(encoding="utf-8")
        self.assertIn("conversation.event", jsonl)
        self.assertNotIn("other-run", (extract / "app.jsonl").read_text(encoding="utf-8"))
        self.assertNotIn("foreign", "".join(names))
        turn = json.loads((extract / "core_diag" / "turn-t1.json").read_text(encoding="utf-8"))
        self.assertEqual(turn["raw_model_content"][:2], '{"')
        self.assertEqual(
            (extract / "system_prompt.txt").read_text(encoding="utf-8"),
            "SYSTEM PROMPT FULL",
        )

    def test_diag_does_not_truncate_when_enabled(self) -> None:
        long_text = "x" * 5000
        logging_util.log_conversation_event("typed", long_text, source="typed")
        plain = (logging_util.day_dir() / "conversation.txt").read_text(encoding="utf-8")
        self.assertIn(long_text, plain)
        self.assertNotIn("[+", plain)


if __name__ == "__main__":
    unittest.main()
