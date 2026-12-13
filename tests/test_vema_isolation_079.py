"""Stage-1 safety: VEMA egress isolation + unsupported local routing (0.0.79)."""

from __future__ import annotations

import os
import unittest
from unittest import mock

from context.local_capability import (
    classify_local_capability,
    is_unsupported_local_command,
    unsupported_local_user_message,
)
from context.maestro_client import (
    HttpMaestroClient,
    MaestroClientError,
    VemaConfig,
    maestro_client_from_mapping,
)
from context.pydantic_ai_backend import VegaDeps, _dispatch_tool
from context.vema_egress import (
    VemaEgressBlocked,
    allow_vema_http_client_path,
    assert_live_vema_allowed,
    force_stub_transport_in_tests,
    in_automated_test,
    live_vema_allowed,
)


class TestVemaEgressGuard(unittest.TestCase):
    def setUp(self) -> None:
        self._env = {
            k: os.environ.get(k)
            for k in (
                "VEGA_ALLOW_LIVE_VEMA",
                "VEGA_TEST_MODE",
                "VEGA_UNDER_TEST",
                "PYTEST_CURRENT_TEST",
            )
        }
        os.environ["VEGA_TEST_MODE"] = "1"
        os.environ.pop("VEGA_ALLOW_LIVE_VEMA", None)

    def tearDown(self) -> None:
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_detects_test_mode(self) -> None:
        self.assertTrue(in_automated_test())
        self.assertFalse(live_vema_allowed())
        self.assertTrue(force_stub_transport_in_tests())

    def test_assert_blocks_without_opt_in(self) -> None:
        with self.assertRaises(VemaEgressBlocked):
            assert_live_vema_allowed(path="/vema/v1/work", source="test")

    def test_opt_in_allows(self) -> None:
        os.environ["VEGA_ALLOW_LIVE_VEMA"] = "1"
        assert_live_vema_allowed(path="/vema/v1/work")
        self.assertTrue(live_vema_allowed())

    def test_context_manager_allows_mocked_client_path(self) -> None:
        with allow_vema_http_client_path():
            assert_live_vema_allowed(path="/vema/v1/health")
        with self.assertRaises(VemaEgressBlocked):
            assert_live_vema_allowed(path="/vema/v1/work")

    def test_http_client_blocks_before_network(self) -> None:
        cfg = VemaConfig(
            enabled=True,
            transport="http",
            base_url="http://127.0.0.1:18765",
            token="test-token-not-real",
        )
        with allow_vema_http_client_path():
            client = HttpMaestroClient(config=cfg, timeout_s=1.0)
        # Outside the allow context, work must fail closed before urlopen.
        with mock.patch("urllib.request.urlopen") as urlopen:
            with self.assertRaises(MaestroClientError) as ctx:
                client.work(prompt="should not leave the host", client_request_id="abc")
            self.assertIn("egress blocked", str(ctx.exception).casefold())
            urlopen.assert_not_called()

    def test_factory_forces_stub_in_tests(self) -> None:
        from context.vema_egress import force_stub_transport_in_tests

        self.assertTrue(force_stub_transport_in_tests())
        # Prefer stub even when config asks for http (no live client object).
        try:
            client = maestro_client_from_mapping(
                {
                    "enabled": True,
                    "transport": "http",
                    "base_url": "http://127.0.0.1:18765",
                    "token": "test-token-not-real",
                }
            )
        except MaestroClientError as exc:
            # Stub may require jsonschema in some envs; force-stub path still ran.
            self.assertIn("jsonschema", str(exc).casefold())
            return
        self.assertEqual(type(client).__name__, "StubMaestroClient")


class TestUnsupportedLocalRouting(unittest.TestCase):
    def test_open_safari_unsupported(self) -> None:
        self.assertTrue(is_unsupported_local_command("open safari"))
        self.assertTrue(is_unsupported_local_command("Open Safari"))
        self.assertTrue(is_unsupported_local_command("Abre Safari"))
        d = classify_local_capability("open safari")
        self.assertEqual(d.kind, "unsupported_local")
        self.assertEqual(d.app, "safari")
        msg = unsupported_local_user_message("open safari")
        self.assertIn("safari", msg.casefold())
        self.assertIn("Maestro", msg)

    def test_open_chrome_supported_shape(self) -> None:
        d = classify_local_capability("Open Chrome")
        self.assertEqual(d.kind, "supported_local")

    def test_explicit_maestro_safari_support_not_local(self) -> None:
        d = classify_local_capability(
            "Ask Maestro to implement Safari support in VEGA"
        )
        self.assertEqual(d.kind, "explicit_maestro")

    def test_rtf_investigation_not_local(self) -> None:
        d = classify_local_capability("What is happening with RTF.de?")
        self.assertIn(d.kind, {"not_local", "explicit_maestro"})

    def test_dispatch_blocks_maestro_work_for_safari(self) -> None:
        deps = VegaDeps(original_user_text="open safari")
        calls: list[str] = []

        def boom(**_kwargs: object) -> str:
            calls.append("hit")
            return '{"ok": true}'

        deps.mock_handlers = {"maestro_work": boom}
        out = _dispatch_tool(deps, "maestro_work", {"prompt": "open safari"})
        self.assertEqual(calls, [])
        self.assertIn("unsupported_local", out.casefold() + out)
        # Structured ok:false
        self.assertIn('"ok"', out.casefold())
        self.assertIn("false", out.casefold())

    def test_dispatch_allows_real_project_work(self) -> None:
        deps = VegaDeps(original_user_text="Investigate RTF.de")

        def ok_work(**_kwargs: object) -> str:
            return (
                '{"ok": true, "request_id": "req_eval_work", '
                '"state": "running", "session_ref": "vs_eval"}'
            )

        deps.mock_handlers = {"maestro_work": ok_work}
        out = _dispatch_tool(
            deps, "maestro_work", {"prompt": "Investigate RTF.de status"}
        )
        self.assertIn("req_eval_work", out)

    def test_duplicate_maestro_work_suppressed(self) -> None:
        deps = VegaDeps(original_user_text="Investigate Satisfecho POS")
        n = {"count": 0}

        def ok_work(**_kwargs: object) -> str:
            n["count"] += 1
            return (
                '{"ok": true, "request_id": "req_1", "state": "running", '
                '"session_ref": "vs_1", "client_request_id": "cid_host"}'
            )

        deps.mock_handlers = {"maestro_work": ok_work}
        first = _dispatch_tool(
            deps, "maestro_work", {"prompt": "Investigate Satisfecho POS"}
        )
        second = _dispatch_tool(
            deps, "maestro_work", {"prompt": "Investigate Satisfecho POS again"}
        )
        self.assertEqual(n["count"], 1)
        self.assertIn("req_1", first)
        self.assertIn("duplicate", second.casefold())
        self.assertIn("req_1", second)


if __name__ == "__main__":
    unittest.main()
