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


if __name__ == "__main__":
    unittest.main()
