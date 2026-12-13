"""VEGA Smart Session client prep (mocked Maestro; flag-gated)."""

from __future__ import annotations

import unittest

from context.llm_response import STATUS_DELEGATE_TO_MAESTRO, validate_llm_response_obj
from context.maestro_client import HttpMaestroClient, VemaConfig
from context.vema_clarify import (
    PendingClarification,
    clear_pending_clarification,
    get_pending_clarification,
    set_pending_clarification,
    take_pending_clarification,
)
from context.vema_compat import parse_maestro_work_response, user_message_for_resolution
from context.vema_session_cache import (
    MaestroSessionCache,
    clear_maestro_session_cache,
    get_maestro_session_cache,
    reset_maestro_session_cache_for_tests,
)


class CacheTests(unittest.TestCase):

    def setUp(self) -> None:
        reset_maestro_session_cache_for_tests()

    def tearDown(self) -> None:
        clear_maestro_session_cache()

    def test_remember_and_alias(self) -> None:
        c = MaestroSessionCache(max_entries=3)
        c.remember(session_ref="vs_aaa", topic="Android particles")
        c.remember(session_ref="vs_bbb", topic="Other")
        self.assertEqual(c.resolve_alias("recent_1"), "vs_bbb")
        self.assertEqual(c.resolve_alias("recent_2"), "vs_aaa")
        self.assertIsNone(c.resolve_alias("recent_9"))

    def test_clear_global(self) -> None:
        get_maestro_session_cache().remember(session_ref="vs_z", topic="z")
        clear_maestro_session_cache()
        self.assertEqual(get_maestro_session_cache().list_for_prompt(), [])


class SchemaContinuationTests(unittest.TestCase):
    def test_work_previous_with_choice(self) -> None:
        obj = {
            "status": STATUS_DELEGATE_TO_MAESTRO,
            "answer": None,
            "maestro_request": {
                "kind": "work",
                "prompt": "Continue particle optimization without shader changes.",
                "continuation": "previous",
                "session_choice": "recent_1",
            },
        }
        got = validate_llm_response_obj(obj)
        self.assertTrue(got.ok, got.reason)
        assert got.response and got.response.maestro_request
        self.assertEqual(got.response.maestro_request.continuation, "previous")
        self.assertEqual(got.response.maestro_request.session_choice, "recent_1")

    def test_new_drops_session_choice(self) -> None:
        obj = {
            "status": STATUS_DELEGATE_TO_MAESTRO,
            "answer": None,
            "maestro_request": {
                "kind": "work",
                "prompt": "Start unrelated Redmine work",
                "continuation": "new",
                "session_choice": "recent_1",
            },
        }
        got = validate_llm_response_obj(obj)
        self.assertTrue(got.ok, got.reason)
        assert got.response and got.response.maestro_request
        self.assertEqual(got.response.maestro_request.continuation, "new")
        self.assertIsNone(got.response.maestro_request.session_choice)

    def test_query_ignores_continuation(self) -> None:
        obj = {
            "status": STATUS_DELEGATE_TO_MAESTRO,
            "answer": None,
            "maestro_request": {
                "kind": "query",
                "prompt": "List sessions",
                "continuation": "previous",
                "session_choice": "recent_1",
            },
        }
        got = validate_llm_response_obj(obj)
        self.assertTrue(got.ok, got.reason)
        assert got.response and got.response.maestro_request
        self.assertIsNone(got.response.maestro_request.continuation)


class CompatTests(unittest.TestCase):
    def test_parse_create_running(self) -> None:
        res = parse_maestro_work_response(
            {
                "ok": True,
                "action": "create",
                "state": "running",
                "message": "persist session started",
                "request_id": "abc",
                "session_ref": "vs_new",
                "thread_id": 123,
            }
        )
        self.assertEqual(res.action, "create")
        self.assertEqual(res.phase, "running")
        msg = user_message_for_resolution(res)
        self.assertTrue(
            "not the final result" in msg.casefold()
            or "not verified project findings" in msg.casefold()
            or "request state" in msg.casefold()
        )

    def test_clarify(self) -> None:
        res = parse_maestro_work_response(
            {
                "ok": True,
                "action": "clarify",
                "state": "need_clarification",
                "message": "Two sessions might match.",
                "candidates": [{"ref": "vs_1"}, {"ref": "vs_2"}],
            }
        )
        self.assertEqual(res.phase, "need_clarification")
        self.assertEqual(len(res.candidates), 2)


class ClarifyStateTests(unittest.TestCase):
    def tearDown(self) -> None:
        clear_pending_clarification()

    def test_pending_take(self) -> None:
        set_pending_clarification(
            PendingClarification(
                request_id="r1",
                prompt="continue",
                message="which?",
                candidates=[{"ref": "a"}, {"ref": "b"}],
            )
        )
        self.assertIsNotNone(get_pending_clarification())
        item = take_pending_clarification()
        assert item is not None
        self.assertEqual(item.request_id, "r1")
        self.assertIsNone(get_pending_clarification())


class ConfigFlagTests(unittest.TestCase):
    def test_flag_default_false(self) -> None:
        cfg = VemaConfig.from_mapping({"enabled": True, "transport": "http"})
        self.assertFalse(cfg.smart_session_client)


class HttpWorkSessionRefTests(unittest.TestCase):

    def setUp(self) -> None:
        import os
        self._prev_allow_live_vema = os.environ.get("VEGA_ALLOW_LIVE_VEMA")
        os.environ["VEGA_ALLOW_LIVE_VEMA"] = "1"  # mocked urllib only

    def tearDown(self) -> None:
        import os
        if getattr(self, "_prev_allow_live_vema", None) is None:
            os.environ.pop("VEGA_ALLOW_LIVE_VEMA", None)
        else:
            os.environ["VEGA_ALLOW_LIVE_VEMA"] = self._prev_allow_live_vema

    def test_work_includes_session_ref_hint(self) -> None:
        cfg = VemaConfig(
            enabled=True,
            transport="http",
            base_url="http://127.0.0.1:9",
            token="x",
            smart_session_client=True,
        )
        client = HttpMaestroClient(config=cfg)
        captured: dict = {}

        def _fake(method, path, body=None):  # noqa: ANN001
            captured["body"] = body
            return {
                "ok": True,
                "action": "resume",
                "state": "accepted",
                "message": "ok",
                "session_ref": "vs_keep",
                "request_id": "rid",
            }

        client._request = _fake  # type: ignore[method-assign]
        client.work(prompt="continue", session_ref="vs_keep")
        body = captured.get("body") or {}
        self.assertEqual(body.get("session_ref"), "vs_keep")
        hints = body.get("hints") or {}
        self.assertEqual(hints.get("session_ref"), "vs_keep")
        self.assertNotIn("prefer", hints)


if __name__ == "__main__":
    unittest.main()


class VoiceClarifyTests(unittest.TestCase):
    def tearDown(self) -> None:
        clear_pending_clarification()

    def test_voice_ordinal(self) -> None:
        from context.vema_clarify import pick_candidate_index_from_voice, try_voice_select_pending

        self.assertEqual(pick_candidate_index_from_voice("the second one", n=3), 1)
        self.assertEqual(pick_candidate_index_from_voice("el segundo", n=3), 1)
        self.assertEqual(pick_candidate_index_from_voice("opción 2", n=3), 1)
        self.assertIsNone(pick_candidate_index_from_voice("continue the android work please", n=3))
        set_pending_clarification(
            PendingClarification(
                request_id="r2",
                prompt="continue particles",
                message="which?",
                candidates=[{"ref": "vs_a"}, {"ref": "vs_b"}],
            )
        )
        got = try_voice_select_pending("the second one")
        assert got is not None
        pending, ref = got
        self.assertEqual(ref, "vs_b")
        self.assertEqual(pending.request_id, "r2")
        self.assertIsNone(get_pending_clarification())


class PromptAliasInjectionTests(unittest.TestCase):
    def tearDown(self) -> None:
        clear_maestro_session_cache()
        clear_pending_clarification()

    def test_aliases_in_user_prompt_when_provided(self) -> None:
        from context.orchestrate import build_orchestration_user_prompt

        text = build_orchestration_user_prompt(
            "continue that",
            "",
            recent_maestro_sessions=[{"alias": "recent_1", "topic": "Android particles"}],
        )
        self.assertIn("recent_1", text)
        self.assertIn("Android particles", text)
        self.assertIn("Recent Maestro work aliases", text)

    def test_flag_off_omits_alias_block(self) -> None:
        from context.orchestrate import build_orchestration_user_prompt

        text = build_orchestration_user_prompt("continue that", "")
        self.assertNotIn("Recent Maestro work aliases", text)


class ContractV0635Tests(unittest.TestCase):
    def tearDown(self) -> None:
        clear_pending_clarification()
        clear_maestro_session_cache()

    def test_clarify_options_parsed(self) -> None:
        res = parse_maestro_work_response(
            {
                "ok": True,
                "action": "clarify",
                "state": "need_clarification",
                "request_id": "srv-1",
                "message": "Which session?",
                "clarify_options": [
                    {"ref": "vs_a", "score": 0.4},
                    {"ref": "vs_b", "score": 0.3},
                ],
            }
        )
        self.assertEqual(res.phase, "need_clarification")
        self.assertEqual(res.request_id, "srv-1")
        self.assertEqual([c.get("ref") for c in res.candidates], ["vs_a", "vs_b"])

    def test_status_unavailable_is_error(self) -> None:
        res = parse_maestro_work_response(
            {
                "ok": True,
                "action": "status_unavailable",
                "state": "status_unavailable",
                "message": "resolver failed",
            }
        )
        self.assertEqual(res.phase, "status_unavailable")
        self.assertFalse(res.ok)
        msg = user_message_for_resolution(res)
        self.assertIn("status_unavailable", msg.casefold())
        self.assertNotIn("create", msg.casefold().split("unavailable")[0])

    def test_clarify_continuation_payload(self) -> None:
        cfg = VemaConfig(
            enabled=True,
            transport="http",
            base_url="http://127.0.0.1:9",
            token="x",
            smart_session_client=True,
        )
        client = HttpMaestroClient(config=cfg)
        captured: dict = {}

        def _fake(method, path, body=None):  # noqa: ANN001
            captured["body"] = body
            return {
                "ok": True,
                "action": "resume",
                "state": "queued",
                "message": "enqueue:queued",
                "request_id": "srv-2",
                "data": {"session_ref": "vs_b", "action": "resume"},
            }

        client._request = _fake  # type: ignore[method-assign]
        client.work(
            prompt="",
            client_request_id="new-key-xyz",
            session_ref="vs_b",
            filters={"clarify_request_id": "srv-1"},
        )
        body = captured["body"]
        self.assertEqual(body.get("kind"), "work")
        self.assertEqual(body.get("prompt"), "")
        self.assertEqual(body.get("session_ref"), "vs_b")
        self.assertEqual(body.get("client_request_id"), "new-key-xyz")
        self.assertEqual(
            (body.get("filters") or {}).get("clarify_request_id"), "srv-1"
        )
        self.assertNotEqual(body.get("client_request_id"), "srv-1")
        self.assertNotIn("prefer", body.get("hints") or {})

    def test_ordinary_work_omits_prefer(self) -> None:
        cfg = VemaConfig(
            enabled=True,
            transport="http",
            base_url="http://127.0.0.1:9",
            token="x",
            smart_session_client=True,
        )
        client = HttpMaestroClient(config=cfg)
        captured: dict = {}

        def _fake(method, path, body=None):  # noqa: ANN001
            captured["body"] = body
            return {"ok": True, "action": "create", "state": "accepted", "request_id": "n"}

        client._request = _fake  # type: ignore[method-assign]
        client.work(prompt="do the thing", client_request_id="abc")
        body = captured["body"]
        self.assertNotIn("prefer", body.get("hints") or {})
        self.assertNotIn("session_ref", body)

