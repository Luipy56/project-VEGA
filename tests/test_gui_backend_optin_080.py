"""0.0.80: opt-in backend env + mock VEMA never hits HTTP."""

from __future__ import annotations

import os
import unittest
from unittest import mock


class TestBackendEnv(unittest.TestCase):
    def setUp(self) -> None:
        self._prev = os.environ.get("VEGA_AGENT_BACKEND")
        os.environ.pop("VEGA_AGENT_BACKEND", None)

    def tearDown(self) -> None:
        if self._prev is None:
            os.environ.pop("VEGA_AGENT_BACKEND", None)
        else:
            os.environ["VEGA_AGENT_BACKEND"] = self._prev

    def test_env_overrides_config(self) -> None:
        from context.agent_local_client import agent_backend_name

        os.environ["VEGA_AGENT_BACKEND"] = "pydantic_ai"
        self.assertEqual(
            agent_backend_name({"agent": {"backend": "agent_local"}}),
            "pydantic_ai",
        )

    def test_default_without_env_is_config(self) -> None:
        from context.agent_local_client import agent_backend_name

        self.assertEqual(
            agent_backend_name({"agent": {"backend": "agent_local"}}),
            "agent_local",
        )


class TestMockDispatch(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["VEGA_VEMA_MOCK"] = "1"
        os.environ["VEGA_AGENT_BACKEND"] = "pydantic_ai"
        os.environ["VEGA_TEST_MODE"] = "1"
        os.environ.pop("VEGA_ALLOW_LIVE_VEMA", None)

    def tearDown(self) -> None:
        os.environ.pop("VEGA_VEMA_MOCK", None)
        os.environ.pop("VEGA_AGENT_BACKEND", None)

    def test_safari_no_http(self) -> None:
        from context.agent_local_orchestrate import dispatch_orchestrate

        with mock.patch("urllib.request.urlopen") as urlopen:
            r = dispatch_orchestrate(None, "Open Safari")
        urlopen.assert_not_called()
        self.assertEqual(r.status, "unsupported_local")
        self.assertIn("safari", (r.text or "").casefold())


if __name__ == "__main__":
    unittest.main()
