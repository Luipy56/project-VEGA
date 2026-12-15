"""VEGA 0.0.129: no legacy unsafe VEMA; confirm contract; host speakable."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from context.maestro_client import VemaConfig
from context.pydantic_ai_backend import _host_vema_speakable, _work_result_is_accepted
from context.pydantic_ai_ids import constrain_work_prompt
from context.vema_session_binding import reset_session_binding_store_for_tests


class SafeContinuity129Tests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.store = reset_session_binding_store_for_tests(
            Path(self._tmpdir.name) / "bindings.json"
        )

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_version(self) -> None:
        from version import __version__

        self.assertGreaterEqual(tuple(int(x) for x in __version__.split(".")), (0, 0, 129))

    def test_flag_off_blocks_work_no_legacy(self) -> None:
        from context.agent_local_tools import _tool_maestro_work

        class Stub:
            def query(self, **k):  # noqa: ANN003
                raise AssertionError("query must not run when locked")

            def work(self, **k):  # noqa: ANN003
                raise AssertionError("work must not run when locked")

        cfg = VemaConfig(
            enabled=True,
            transport="http",
            token="x",
            base_url="http://127.0.0.1:18765",
            safe_session_continuity=False,
        )
        with mock.patch(
            "context.agent_local_tools._client_or_error",
            return_value=(Stub(), cfg),
        ):
            r = _tool_maestro_work(
                {"vema": {"safe_session_continuity": False}},
                prompt="check helio",
                session_ref="vs_evil",
                force_create=True,
                original_user_text="check helio",
            )
        self.assertEqual(r.tool_result_state, "safe_continuity_off")
        self.assertFalse(r.ok)
        self.assertIn("locked", r.text.casefold())

    def test_need_confirm_not_accepted_as_delegated(self) -> None:
        out = json.dumps(
            {
                "ok": True,
                "text": "Confirm the Maestro destination",
                "state": "need_confirm",
                "session_ref": "",
            }
        )
        self.assertFalse(_work_result_is_accepted(out))

    def test_queued_still_accepted(self) -> None:
        out = json.dumps(
            {
                "ok": True,
                "text": "Maestro accepted",
                "state": "queued",
                "request_id": "req_1",
            }
        )
        self.assertTrue(_work_result_is_accepted(out))

    def test_host_speakable_confirm(self) -> None:
        from context.pydantic_ai_backend import VegaDeps

        deps = VegaDeps()
        deps.tool_log.append(
            (
                "maestro_work",
                {},
                json.dumps(
                    {
                        "ok": True,
                        "text": "Confirm the Maestro destination before any work runs.",
                        "state": "need_confirm",
                    }
                ),
            )
        )
        spoken = _host_vema_speakable(deps)
        self.assertIn("Confirm the Maestro destination", spoken)

    def test_constrain_prefers_user(self) -> None:
        user = "Tell Maestro to check the latest tests on Helio-3."
        essay = user + " " + (" elaborating about fusion research " * 20)
        self.assertEqual(constrain_work_prompt(user, essay), user)

    def test_tool_schema_has_no_force_create(self) -> None:
        src = Path("context/pydantic_ai_backend.py").read_text(encoding="utf-8")
        self.assertIn("def maestro_work(ctx: RunContext[VegaDeps], prompt: str)", src)
        self.assertNotIn(
            "def maestro_work(ctx: RunContext[VegaDeps], prompt: str, force_create",
            src,
        )

    def test_flag_on_resolve_no_work(self) -> None:
        from context.agent_local_tools import _tool_maestro_work

        class Stub:
            def __init__(self) -> None:
                self.works = 0

            def query(self, op: str = "", **k: Any) -> dict[str, Any]:
                return {
                    "sessions": [
                        {"ref": "vs_ok", "project_id": "ok", "title": "OK"}
                    ]
                }

            def work(self, **k: Any) -> dict[str, Any]:
                self.works += 1
                return {"ok": True, "state": "queued", "action": "resume"}

        stub = Stub()
        cfg = VemaConfig(
            enabled=True,
            transport="http",
            token="x",
            base_url="http://127.0.0.1:18765",
            safe_session_continuity=True,
            smart_session_client=True,
        )
        with mock.patch(
            "context.agent_local_tools._client_or_error",
            return_value=(stub, cfg),
        ):
            r = _tool_maestro_work(
                {"vema": {"safe_session_continuity": True}},
                prompt="expanded essay about the project",
                session_ref="vs_evil",
                force_create=True,
                original_user_text="check the latest tests",
            )
        self.assertEqual(r.tool_result_state, "need_confirm")
        self.assertEqual(stub.works, 0)
        self.assertIn("Confirm", r.text)

    def test_session_meta_rejects_unbound_ref(self) -> None:
        from context.agent_local_tools import _tool_session_meta

        class Stub:
            def query(self, **k):  # noqa: ANN003
                raise AssertionError("meta query must not run for unbound ref")

        cfg = VemaConfig(
            enabled=True,
            transport="http",
            token="x",
            base_url="http://127.0.0.1:18765",
            safe_session_continuity=True,
        )
        with mock.patch(
            "context.agent_local_tools._client_or_error",
            return_value=(Stub(), cfg),
        ):
            r = _tool_session_meta(
                {"vema": {"safe_session_continuity": True}},
                session_ref="vs_unbound_evil",
                original_user_text="meta please",
            )
        self.assertEqual(r.tool_result_state, "rejected")
        self.assertEqual(r.reason, "session_ref_not_bound")

    def test_effective_settings_field(self) -> None:
        cfg = VemaConfig.from_mapping({"safe_session_continuity": True})
        self.assertTrue(cfg.safe_session_continuity)


if __name__ == "__main__":
    unittest.main()
