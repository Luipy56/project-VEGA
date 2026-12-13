"""Default Qwen backend is pydantic_ai; explicit overrides still win."""

from __future__ import annotations

import os
import unittest


class TestDefaultBackend(unittest.TestCase):
    def setUp(self) -> None:
        self._prev = os.environ.get("VEGA_AGENT_BACKEND")
        os.environ.pop("VEGA_AGENT_BACKEND", None)

    def tearDown(self) -> None:
        if self._prev is None:
            os.environ.pop("VEGA_AGENT_BACKEND", None)
        else:
            os.environ["VEGA_AGENT_BACKEND"] = self._prev

    def test_empty_config_defaults_to_pydantic_ai(self) -> None:
        from context.agent_local_client import agent_backend_name

        self.assertEqual(agent_backend_name({}), "pydantic_ai")

    def test_explicit_agent_local_still_works(self) -> None:
        from context.agent_local_client import agent_backend_name

        self.assertEqual(
            agent_backend_name({"agent": {"backend": "agent_local"}}),
            "agent_local",
        )

    def test_env_override_agent_local(self) -> None:
        from context.agent_local_client import agent_backend_name

        os.environ["VEGA_AGENT_BACKEND"] = "agent_local"
        self.assertEqual(
            agent_backend_name({"agent": {"backend": "pydantic_ai"}}),
            "agent_local",
        )


if __name__ == "__main__":
    unittest.main()
