"""Unit tests for mascot gaze / blink / compose helpers (Node runs ui_assets/mascot.js)."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MASCOT_JS = ROOT / "ui_assets" / "mascot.js"

NODE_HARNESS = r"""
const fs = require("fs");
const path = process.argv[1];
global.window = global;
global.document = {
  hasFocus: () => true,
  visibilityState: "visible",
  addEventListener: () => {},
  removeEventListener: () => {},
};
global.localStorage = { getItem: () => null, setItem: () => {} };
global.performance = { now: () => 0 };
global.matchMedia = () => ({ matches: false });
global.requestAnimationFrame = () => 0;
global.cancelAnimationFrame = () => {};
eval(fs.readFileSync(path, "utf8"));
const M = global.VegaMascot;
const out = {};

// clampGaze
{
  const g = M.clampGaze(0.5, -0.5);
  out.clamp = Math.abs(g.x) <= M.GAZE.maxX + 1e-9 && Math.abs(g.y) <= M.GAZE.maxY + 1e-9;
}

// saccade duration in band
{
  const d0 = M.saccadeDurationMs(0, 0);
  const d1 = M.saccadeDurationMs(M.GAZE.maxX, M.GAZE.maxY);
  out.saccade =
    d0 >= M.GAZE.saccadeMinMs - 1e-6 &&
    d1 <= M.GAZE.saccadeMaxMs + 1e-6 &&
    d1 >= d0;
}

// blink envelope asymmetric: peaks mid, ends at 0
{
  const mid = M.blinkEnvelope(0.4);
  const end = M.blinkEnvelope(1);
  const start = M.blinkEnvelope(0);
  out.blink = start === 0 && end === 0 && mid > 0.9;
}

// eye scale hard-cap asymmetry
{
  const s = M.clampEyeScales(1.4, 0.7);
  out.asym =
    Math.abs(s.leftH - s.rightH) <= M.EXPR.asymMax + 1e-9 &&
    s.leftH <= M.EXPR.heightMax + 1e-9 &&
    s.rightH >= M.EXPR.heightMin - 1e-9;
}

// composition keeps gaze clamped and blink applied
{
  const p = M.composeEyePose({ x: 9, y: -9 }, { leftH: 1.1, rightH: 1.0 }, 0.5);
  out.compose =
    Math.abs(p.gazeX) <= M.GAZE.maxX + 1e-9 &&
    p.leftH < 1.1 &&
    p.blink === 0.5;
}

// weighted pick deterministic with seeded rng
{
  let i = 0;
  const seq = [0.01, 0.5, 0.99];
  const rng = () => seq[i++ % seq.length];
  const a = M.pickWeighted(M.BEHAVIOR.weights, rng);
  const b = M.pickWeighted(M.BEHAVIOR.weights, rng);
  const c = M.pickWeighted(M.BEHAVIOR.weights, rng);
  out.weights =
    a === "idle_relaxed" &&
    b === "observing" &&
    c === "searching";
}

// no sinusoidal scan constants left as public API
out.noScanApi = !("scanX" in (M.AMBIENT || {}));

console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node not available")
class MascotGazeHelperTests(unittest.TestCase):
    def test_gaze_blink_compose_helpers(self) -> None:
        self.assertTrue(MASCOT_JS.is_file())
        proc = subprocess.run(
            ["node", "-e", NODE_HARNESS, str(MASCOT_JS)],
            check=False,
            capture_output=True,
            text=True,
            cwd=str(ROOT),
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"node harness failed:\n{proc.stderr}\n{proc.stdout}",
        )
        result = json.loads(proc.stdout.strip().splitlines()[-1])
        for key, ok in result.items():
            self.assertTrue(ok, msg=f"helper check failed: {key} → {result}")


if __name__ == "__main__":
    unittest.main()
