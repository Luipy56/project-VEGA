"""Reliability / continuity / duplicate-guard regressions (VEGA 0.0.70)."""

from __future__ import annotations

import unittest
from unittest import mock

from context.interaction import (
    begin_interaction,
    claim_semantic_work,
    finish_semantic_work,
    reset_interaction_state_for_tests,
)
from context.vema_egress import allow_vema_http_client_path
from context.maestro_client import HttpMaestroClient, MaestroClientError, VemaConfig
from context.orchestrate import (
    build_orchestration_user_prompt,
    clear_orchestration_conversation,
    list_vega_turns,
    record_vega_turn,
)
from context.router import VEMA_INTENT, answer_vema_query
from context.vema_errors import classify_exception, outcome_state_for_error, user_message_for_error
from context.vema_session_cache import clear_maestro_session_cache, get_maestro_session_cache


class InteractionGuardTests(unittest.TestCase):

    def setUp(self) -> None:
        reset_interaction_state_for_tests()

    def tearDown(self) -> None:
        reset_interaction_state_for_tests()

    def test_one_work_per_interaction(self) -> None:
        iid = begin_interaction(source="test")
        ok1, cid1, _ = claim_semantic_work(iid)
        ok2, cid2, deny = claim_semantic_work(iid)
        self.assertTrue(ok1)
        self.assertFalse(ok2)
        self.assertEqual(deny, "work_already_in_flight")
        self.assertEqual(cid1, cid2)
        finish_semantic_work(iid, client_request_id=cid1, uncertain=False, prompt="x")
        # confirmed finish blocks another claim on same interaction
        ok3, _, deny3 = claim_semantic_work(iid)
        self.assertFalse(ok3)
        self.assertEqual(deny3, "work_already_finished")

    def test_uncertain_retry_reuses_client_request_id(self) -> None:
        iid = begin_interaction(source="test")
        ok, cid, _ = claim_semantic_work(iid)
        self.assertTrue(ok)
        finish_semantic_work(iid, client_request_id=cid, uncertain=True, prompt="same")
        ok2, cid2, _ = claim_semantic_work(iid, reuse_uncertain=True)
        self.assertTrue(ok2)
        self.assertEqual(cid, cid2)

    def test_separate_interactions_not_deduped(self) -> None:
        a = begin_interaction(source="a")
        b = begin_interaction(source="b")
        ok_a, cid_a, _ = claim_semantic_work(a)
        ok_b, cid_b, _ = claim_semantic_work(b)
        self.assertTrue(ok_a and ok_b)
        self.assertNotEqual(cid_a, cid_b)


class ContinuityTests(unittest.TestCase):
    def tearDown(self) -> None:
        clear_orchestration_conversation()

    def test_vema_turn_recorded_and_visible_to_followup_pack(self) -> None:
        clear_orchestration_conversation()
        self.assertTrue(
            record_vega_turn(
                "ask Maestro to check Helio-3 The Lab status",
                "Maestro (resume) → state `queued` (not the final result).",
                kind="vema",
                session_ref="vs_lab",
                project_id="helio-3-the-lab",
                status="queued",
                operation="work",
                maestro_request_id="rid1",
                interaction_id="act1",
                client_request_id="cid1",
            )
        )
        turns = list_vega_turns()
        self.assertEqual(len(turns), 1)
        self.assertEqual(turns[0].session_ref, "vs_lab")
        self.assertEqual(turns[0].project_id, "helio-3-the-lab")
        prompt = build_orchestration_user_prompt(
            "And check the pending tasks in that same project.",
            "",
            prior_turns=tuple(turns),
        )
        self.assertIn("Helio-3 The Lab", prompt)
        self.assertIn("vs_lab", prompt)
        self.assertIn("that same project", prompt)
        self.assertNotIn("16 active session", prompt.casefold())

    def test_dedupe_double_record(self) -> None:
        clear_orchestration_conversation()
        self.assertTrue(record_vega_turn("q", "a", interaction_id="x", kind="vema"))
        self.assertFalse(record_vega_turn("q", "a", interaction_id="x", kind="vema"))
        self.assertEqual(len(list_vega_turns()), 1)


class TimeoutClassifyTests(unittest.TestCase):
    def test_timeout_not_rejection(self) -> None:
        c = classify_exception(TimeoutError("timed out"))
        self.assertEqual(c.error_type, "http_timeout")
        self.assertTrue(c.uncertain)
        self.assertEqual(outcome_state_for_error(c), "Timeout")
        msg = user_message_for_error(c, client_request_id="abc123def456")
        self.assertIn("not a confirmed rejection", msg.casefold())
        self.assertNotIn("create failed", msg.casefold())

    def test_http_client_maps_timeout_error(self) -> None:
        cfg = VemaConfig(
            enabled=True,
            transport="http",
            base_url="http://127.0.0.1:9",
            token="x",
            smart_session_client=True,
        )
        client = HttpMaestroClient(config=cfg, timeout_s=1.0)

        def boom(*_a, **_k):  # noqa: ANN001
            raise TimeoutError("timed out")

        with allow_vema_http_client_path():
            with mock.patch("urllib.request.urlopen", side_effect=boom):
                with self.assertRaises(MaestroClientError) as ctx:
                    client.work(prompt="x", client_request_id="c1")
        self.assertIn("timeout", str(ctx.exception).casefold())


class RouterDuplicateAndMruTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_interaction_state_for_tests()
        clear_maestro_session_cache()

    def tearDown(self) -> None:
        reset_interaction_state_for_tests()
        clear_maestro_session_cache()

    def test_two_callbacks_one_work(self) -> None:
        calls: list[dict] = []

        class Fake:
            def work(self, **kwargs):  # noqa: ANN003
                calls.append(kwargs)
                return {
                    "ok": True,
                    "action": "resume",
                    "state": "queued",
                    "request_id": "srv1",
                    "data": {"session_ref": "vs_lab", "action": "resume"},
                }

        cfg = VemaConfig(enabled=True, transport="http", dry_run=False)
        iid = begin_interaction(source="test")
        with mock.patch("context.router.is_vema_query", return_value=True), mock.patch(
            "context.router.sanitize_for_maestro"
        ) as san:
            san.return_value = mock.Mock(
                ok=True,
                title="Helio status",
                prompt="check Helio-3 The Lab",
                reason="ok",
                elapsed_ms=1.0,
            )
            r1 = answer_vema_query(
                "ask maestro about helio",
                vema_config=cfg,
                maestro=Fake(),  # type: ignore[arg-type]
                sanitize_client=None,
                interaction_id=iid,
            )
            r2 = answer_vema_query(
                "ask maestro about helio",
                vema_config=cfg,
                maestro=Fake(),  # type: ignore[arg-type]
                sanitize_client=None,
                interaction_id=iid,
            )
        self.assertTrue(r1.ok)
        self.assertFalse(r2.ok)
        self.assertEqual(len(calls), 1)
        self.assertEqual(get_maestro_session_cache().resolve_alias("recent_1"), "vs_lab")

    def test_session_ref_from_data(self) -> None:
        clear_maestro_session_cache()
        reset_interaction_state_for_tests()
        cfg = VemaConfig(enabled=True, transport="http")
        iid = begin_interaction(source="t")

        class Fake:
            def work(self, **kwargs):  # noqa: ANN003
                return {
                    "ok": True,
                    "action": "resume",
                    "state": "running",
                    "request_id": "srv2",
                    "data": {"session_ref": "vs_from_data"},
                }

        with mock.patch("context.router.is_vema_query", return_value=True), mock.patch(
            "context.router.sanitize_for_maestro"
        ) as san:
            san.return_value = mock.Mock(
                ok=True, title="t", prompt="p", reason="ok", elapsed_ms=1.0
            )
            r = answer_vema_query(
                "ask maestro x",
                vema_config=cfg,
                maestro=Fake(),  # type: ignore[arg-type]
                interaction_id=iid,
            )
        self.assertEqual(r.session_ref, "vs_from_data")
        self.assertEqual(get_maestro_session_cache().resolve_alias("recent_1"), "vs_from_data")


class LogPrivacyTests(unittest.TestCase):
    def test_log_event_no_token_fields_by_convention(self) -> None:
        from listen.logging_util import log_event
        # Smoke: logging must not raise; callers must not pass tokens.
        log_event(
            "test",
            "privacy.probe",
            level="INFO",
            interaction_id="abc",
            client_request_id="cid",
            prompt_len=12,
        )


if __name__ == "__main__":
    unittest.main()
