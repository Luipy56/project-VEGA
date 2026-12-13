"""Unit tests for mascot visual-state mapping / conflict rules."""

from __future__ import annotations

import unittest

from mascot_state import (
    STATE_DELEGATING,
    STATE_ERROR,
    STATE_EXECUTING,
    STATE_IDLE,
    STATE_LISTENING,
    STATE_MUTED,
    STATE_SPEAKING,
    STATE_SUCCESS,
    STATE_THINKING,
    MascotSignals,
    is_ambient_allowed,
    resolve_mascot_state,
    visual_brightness,
)


class MascotStateMappingTests(unittest.TestCase):
    def test_default_idle(self):
        self.assertEqual(resolve_mascot_state(MascotSignals()), STATE_IDLE)

    def test_wake_armed_alone_is_not_listening(self):
        state = resolve_mascot_state(
            MascotSignals(
                always_enabled=True,
                always_phase="listening",
                wake_armed=True,
            )
        )
        self.assertEqual(state, STATE_IDLE)

    def test_active_capture_is_listening(self):
        self.assertEqual(
            resolve_mascot_state(
                MascotSignals(always_enabled=True, always_phase="capturing")
            ),
            STATE_LISTENING,
        )
        self.assertEqual(
            resolve_mascot_state(MascotSignals(speech_phase="recording")),
            STATE_LISTENING,
        )

    def test_preview_busy_is_thinking_not_executing(self):
        state = resolve_mascot_state(
            MascotSignals(busy=True, execute_mode=False)
        )
        self.assertEqual(state, STATE_THINKING)

    def test_execute_busy_without_orch_is_executing(self):
        state = resolve_mascot_state(
            MascotSignals(busy=True, execute_mode=True)
        )
        self.assertEqual(state, STATE_EXECUTING)

    def test_orch_outranks_executing(self):
        state = resolve_mascot_state(
            MascotSignals(
                busy=True,
                execute_mode=True,
                orch_phase="thinking",
            )
        )
        self.assertEqual(state, STATE_THINKING)

    def test_speaking_requires_playback_signal(self):
        self.assertEqual(
            resolve_mascot_state(MascotSignals(busy=False)),
            STATE_IDLE,
        )
        self.assertEqual(
            resolve_mascot_state(MascotSignals(speaking_playback=True)),
            STATE_SPEAKING,
        )

    def test_force_state_bypasses_mapping(self):
        self.assertEqual(
            resolve_mascot_state(
                MascotSignals(busy=True, force_state="speaking")
            ),
            STATE_SPEAKING,
        )

    def test_transient_error_beats_listening(self):
        state = resolve_mascot_state(
            MascotSignals(
                speech_phase="recording",
                transient="error",
            )
        )
        self.assertEqual(state, STATE_ERROR)

    def test_success_requires_executed(self):
        self.assertEqual(
            resolve_mascot_state(
                MascotSignals(outcome_state="completed", executed=False)
            ),
            STATE_IDLE,
        )
        self.assertEqual(
            resolve_mascot_state(
                MascotSignals(outcome_state="completed", executed=True)
            ),
            STATE_SUCCESS,
        )

    def test_maestro_busy_is_delegating(self):
        state = resolve_mascot_state(
            MascotSignals(busy=True, response_source="maestro")
        )
        self.assertEqual(state, STATE_DELEGATING)

    def test_muted_only_when_idle_candidates(self):
        self.assertEqual(
            resolve_mascot_state(MascotSignals(muted=True)),
            STATE_MUTED,
        )
        self.assertEqual(
            resolve_mascot_state(
                MascotSignals(muted=True, speech_phase="recording")
            ),
            STATE_LISTENING,
        )

    def test_dict_signals_accepted(self):
        self.assertEqual(
            resolve_mascot_state({"busy": True, "execute_mode": False}),
            STATE_THINKING,
        )

    def test_ambient_rules(self):
        self.assertTrue(
            is_ambient_allowed(
                state=STATE_IDLE,
                focused=True,
                ambient_enabled=True,
                reduced_motion=False,
            )
        )
        self.assertFalse(
            is_ambient_allowed(
                state=STATE_IDLE,
                focused=False,
                ambient_enabled=True,
                reduced_motion=False,
            )
        )
        self.assertFalse(
            is_ambient_allowed(
                state=STATE_LISTENING,
                focused=True,
                ambient_enabled=True,
                reduced_motion=False,
            )
        )
        self.assertFalse(
            is_ambient_allowed(
                state=STATE_IDLE,
                focused=True,
                ambient_enabled=True,
                reduced_motion=True,
            )
        )

    def test_brightness_dims_when_unfocused(self):
        focused = visual_brightness(
            state=STATE_IDLE, focused=True, reduced_motion=False
        )
        unfocused = visual_brightness(
            state=STATE_IDLE, focused=False, reduced_motion=False
        )
        self.assertGreater(focused, unfocused)


if __name__ == "__main__":
    unittest.main()
