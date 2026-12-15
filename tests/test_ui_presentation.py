"""Unit tests for Interaction ↔ Companion presentation helpers."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from context.config_io import update_ui_toml
from ui_presentation import (
    COMPANION_HEIGHT,
    COMPANION_WIDTH,
    MODE_COLLAPSING,
    MODE_COMPANION,
    MODE_EXPANDING,
    MODE_INTERACTION,
    clamp_topleft_frame,
    companion_frame_from_interaction,
    ease_out_cubic,
    interpolate_frame,
    next_presentation_state,
    normalize_mode,
    prefs_from_ui_mapping,
    transition_duration_ms,
)


class PresentationMathTests(unittest.TestCase):
    def test_ease_out_cubic_bounds(self) -> None:
        self.assertEqual(ease_out_cubic(0), 0.0)
        self.assertEqual(ease_out_cubic(1), 1.0)
        self.assertGreater(ease_out_cubic(0.5), 0.5)

    def test_interpolate_frame(self) -> None:
        start = (0.0, 0.0, 400.0, 600.0)
        end = (100.0, 50.0, 128.0, 128.0)
        mid = interpolate_frame(start, end, 0.0)
        self.assertEqual(mid, start)
        done = interpolate_frame(start, end, 1.0)
        self.assertEqual(done, end)

    def test_companion_frame_centre_continuity(self) -> None:
        x, y, w, h = companion_frame_from_interaction(100, 200, 400, 600)
        self.assertEqual(w, COMPANION_WIDTH)
        self.assertEqual(h, COMPANION_HEIGHT)
        # Centre of interaction ≈ centre of companion.
        self.assertAlmostEqual(x + w / 2, 100 + 200, delta=1.0)
        self.assertAlmostEqual(y + h / 2, 200 + 300, delta=1.0)

    def test_companion_frame_prefers_saved(self) -> None:
        x, y, w, h = companion_frame_from_interaction(
            0, 0, 400, 600, saved_xy=(42.0, 84.0)
        )
        self.assertEqual((x, y, w, h), (42.0, 84.0, float(COMPANION_WIDTH), float(COMPANION_HEIGHT)))

    def test_clamp_keeps_size(self) -> None:
        screens = [(0.0, 0.0, 1440.0, 900.0)]
        x, y, w, h = clamp_topleft_frame(-500, -500, 128, 128, screens)
        self.assertEqual(w, 128)
        self.assertEqual(h, 128)
        self.assertGreaterEqual(x, 0.0)

    def test_state_machine(self) -> None:
        self.assertEqual(
            next_presentation_state(MODE_INTERACTION, True), MODE_COLLAPSING
        )
        self.assertEqual(
            next_presentation_state(MODE_COMPANION, False), MODE_EXPANDING
        )
        self.assertEqual(
            next_presentation_state(MODE_COLLAPSING, True), MODE_COLLAPSING
        )
        self.assertEqual(
            next_presentation_state(MODE_EXPANDING, False), MODE_EXPANDING
        )

    def test_normalize_mode(self) -> None:
        self.assertEqual(normalize_mode("companion"), MODE_COMPANION)
        self.assertEqual(normalize_mode("collapsing"), MODE_COMPANION)
        self.assertEqual(normalize_mode("expanding"), MODE_INTERACTION)
        self.assertEqual(normalize_mode("nope"), MODE_INTERACTION)

    def test_reduced_motion_duration(self) -> None:
        self.assertLess(transition_duration_ms(True), transition_duration_ms(False))

    def test_prefs_from_ui_mapping(self) -> None:
        prefs = prefs_from_ui_mapping(
            {
                "presentation_mode": "companion",
                "always_on_top": True,
                "window_width": 500,
                "window_height": 700,
                "companion_x": 12,
                "companion_y": 34,
            }
        )
        self.assertEqual(prefs["mode"], MODE_COMPANION)
        self.assertTrue(prefs["always_on_top"])
        self.assertEqual(prefs["companion_x"], 12.0)
        self.assertEqual(prefs["interaction_width"], 500)


class UpdateUiTomlTests(unittest.TestCase):
    def test_update_ui_toml_presentation_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text(
                '[ui]\nwindow_width = 480\nalways_on_top = false\n',
                encoding="utf-8",
            )
            update_ui_toml(
                path,
                always_on_top=True,
                presentation_mode="companion",
                companion_x=10,
                companion_y=20,
                window_width=512,
                window_height=640,
            )
            text = path.read_text(encoding="utf-8")
            self.assertIn("always_on_top = true", text)
            self.assertIn('presentation_mode = "companion"', text)
            self.assertIn("companion_x = 10", text)
            self.assertIn("window_width = 512", text)

    def test_update_ui_toml_empty_section_keeps_newline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text("[ui]", encoding="utf-8")  # no trailing newline
            update_ui_toml(path, interaction_x=9)
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("[ui]interaction", text)
            self.assertIn("[ui]\ninteraction_x = 9\n", text)

    def test_update_ui_toml_nonempty_section_does_not_glue(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text(
                "[ui]\nalways_on_top = false\nwindow_width = 480\n",
                encoding="utf-8",
            )
            update_ui_toml(path, interaction_x=516)
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("[ui]interaction", text)
            self.assertIn("[ui]\ninteraction_x = 516\n", text)
            self.assertIn("always_on_top = false", text)

    def test_update_ui_toml_recovers_glued_and_duplicate_ui(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text(
                "[ui]interaction_x = 516\n\n"
                "window_width = 480\n"
                "always_on_top = false\n"
                "\n[speech]\nlanguage = \"auto\"\n"
                "\n[ui]\ninteraction_y = 181\n",
                encoding="utf-8",
            )
            update_ui_toml(path, companion_x=10)
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.count("[ui]"), 1)
            self.assertNotIn("[ui]interaction", text)
            self.assertIn("interaction_x = 516", text)
            self.assertIn("interaction_y = 181", text)
            self.assertIn("companion_x = 10", text)
            import tomllib

            data = tomllib.loads(text)
            self.assertEqual(data["ui"]["interaction_x"], 516)
            self.assertEqual(data["ui"]["interaction_y"], 181)
            self.assertEqual(data["ui"]["companion_x"], 10)
            self.assertEqual(data["speech"]["language"], "auto")


class UiSourceContractTests(unittest.TestCase):
    def test_api_and_assets_wire_companion(self) -> None:
        root = Path(__file__).resolve().parents[1]
        ui = (root / "ui.py").read_text(encoding="utf-8")
        html = (root / "ui_assets" / "index.html").read_text(encoding="utf-8")
        js = (root / "ui_assets" / "app.js").read_text(encoding="utf-8")
        css = (root / "ui_assets" / "styles.css").read_text(encoding="utf-8")
        self.assertIn("begin_presentation_transition", ui)
        self.assertIn("complete_presentation_transition", ui)
        self.assertIn("show_companion_menu", ui)
        self.assertIn("set_always_on_top", ui)
        self.assertIn("companion-btn", html)
        self.assertIn("Switch to Companion Mode", html)
        self.assertIn("begin_presentation_transition", js)
        self.assertIn("data-presentation", css)
        self.assertIn("companion-mascot-scale", css)


if __name__ == "__main__":
    unittest.main()
