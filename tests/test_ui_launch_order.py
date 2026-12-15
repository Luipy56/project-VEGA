import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class UiLaunchOrderTests(unittest.TestCase):
    def test_menu_bar_not_before_webview_start(self):
        src = (ROOT / "ui.py").read_text(encoding="utf-8")
        run = src.split("def run_app", 1)[1]
        self.assertNotRegex(
            run,
            r"(?m)^\s*_install_menu_bar\(\)\s*$\n\s*webview\.start",
            msg="NSStatusBar must not be created before webview.start()",
        )
        self.assertIn("CGSConnectionByID", run)
        self.assertIn("window.events.loaded", run)
        self.assertIn("webview.start(debug=False)", run)

    def test_always_listen_not_blocking_main(self):
        manager = (ROOT / "listen" / "manager.py").read_text(encoding="utf-8")
        self.assertIn("AppleListenerProcess", manager)
        self.assertNotIn("InProcessAppleListener", manager)
        ui = (ROOT / "ui.py").read_text(encoding="utf-8")
        self.assertIn('name="vega-api-always"', ui)
        self.assertIn("menu_targets", ui)
        self.assertIn("_vega_menu_target_class", ui)
        self.assertNotIn("class Target(NSObject)", ui)
        self.assertNotIn("it._vega_target", ui)
        self.assertIn("Intentionally no evaluate_js here", ui)
        self.assertIn("Always allow close", ui)
        js = (ROOT / "ui_assets" / "app.js").read_text(encoding="utf-8")
        self.assertIn("startAlwaysPoll", js)
        self.assertIn("set_always_listen_locale", ui)
        html = (ROOT / "ui_assets" / "index.html").read_text(encoding="utf-8")
        self.assertIn("always-locale", html)
        self.assertIn("always-listen-main", html)
        self.assertIn("always-engine-whisper", html)
        self.assertIn("engine-pill", html)
        self.assertIn("Enter a command", html)
        self.assertIn("mode-preview", html)
        self.assertIn("context-enabled", html)
        self.assertIn("context-clear-btn", html)
        self.assertIn("other people in the room", html)
        self.assertIn("otras personas en la habitación", html)
        self.assertIn("get_context_settings", ui)
        self.assertIn("set_context_enabled", ui)
        self.assertIn("vema-enabled", html)
        self.assertIn("vema-dry-run", html)
        self.assertIn("vema-ollama-model", html)
        self.assertIn("Maestro (VEMA)", html)
        self.assertIn("get_vema_settings", ui)
        self.assertIn("set_vema_enabled", ui)
        self.assertIn("mascot-slot", html)
        self.assertIn("companion-btn", html)
        self.assertIn("Switch to Companion Mode", html)
        self.assertIn("begin_presentation_transition", ui)
        self.assertIn("mascot-enabled", html)
        self.assertIn("mascot-ambient", html)
        self.assertIn("mascot-reduced-motion", html)
        self.assertIn("mascot-preview-state", html)
        self.assertNotIn("vega-mark-white.png", html)
        self.assertIn('id="run-btn"', html)
        self.assertIn("run-arrow", html)
        self.assertIn("header-hero", html)
        self.assertIn("ready-row", html)
        self.assertIn('src="mascot.js"', html)
        self.assertIn("VegaMascot", js)
        self.assertIn("syncMascot", js)
        self.assertNotIn("Ask VEGA anything", html)
        self.assertNotIn("ca_ES", html)
        self.assertNotIn("es_MX", html)



if __name__ == "__main__":
    unittest.main()
