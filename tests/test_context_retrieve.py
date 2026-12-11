"""Unit tests for Phase 2A temporal retrieval (FEAT 0003)."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.buffer import TemporalFragment
from context.retrieve import (
    format_for_prompt,
    retrieve_last_segments,
    retrieve_near,
    retrieve_recent_cluster,
)


def _ts(hour: int, minute: int, second: int = 0) -> float:
    """Fixed UTC wall times for the 10:30–10:31 product example."""
    return datetime(2026, 12, 11, hour, minute, second, tzinfo=timezone.utc).timestamp()


def _frag(ts: float, text: str, segment_id: int, engine: str = "test") -> TemporalFragment:
    return TemporalFragment(ts=ts, text=text, engine=engine, segment_id=segment_id)


class RetrieveNearTests(unittest.TestCase):
    def setUp(self) -> None:
        # Synthetic timeline matching the product brief.
        self.timeline = [
            _frag(_ts(10, 20, 0), "unrelated morning chatter", 1),
            _frag(_ts(10, 20, 15), "more unrelated talk", 1),
            _frag(_ts(10, 30, 0), "important explanation part one", 2),
            _frag(_ts(10, 30, 40), "important explanation part two", 2),
            _frag(_ts(10, 31, 0), "I've lost my train of thought.", 3),
            _frag(_ts(10, 31, 30), "VEGA what was I saying", 3),
        ]

    def test_neighborhood_1030_to_1031(self) -> None:
        got = retrieve_near(self.timeline, _ts(10, 30, 0), _ts(10, 31, 0))
        texts = [f.text for f in got]
        self.assertEqual(
            texts,
            [
                "important explanation part one",
                "important explanation part two",
                "I've lost my train of thought.",
            ],
        )
        # Older 10:20 talk and the 10:31:30 wake line stay out.
        self.assertTrue(all(_ts(10, 30, 0) <= f.ts <= _ts(10, 31, 0) for f in got))

    def test_empty_buffer(self) -> None:
        self.assertEqual(retrieve_near([], _ts(10, 30, 0), _ts(10, 31, 0)), [])

    def test_swapped_bounds(self) -> None:
        a = retrieve_near(self.timeline, _ts(10, 30, 0), _ts(10, 31, 0))
        b = retrieve_near(self.timeline, _ts(10, 31, 0), _ts(10, 30, 0))
        self.assertEqual(a, b)


class RetrieveLastSegmentsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.frags = [
            _frag(100.0, "a1", 1),
            _frag(101.0, "a2", 1),
            _frag(110.0, "b1", 2),
            _frag(120.0, "c1", 3),
            _frag(121.0, "c2", 3),
        ]

    def test_last_two_segments(self) -> None:
        got = retrieve_last_segments(self.frags, 2)
        self.assertEqual([f.text for f in got], ["b1", "c1", "c2"])

    def test_k_zero_or_empty(self) -> None:
        self.assertEqual(retrieve_last_segments(self.frags, 0), [])
        self.assertEqual(retrieve_last_segments([], 2), [])


class RetrieveRecentClusterTests(unittest.TestCase):
    def test_excludes_older_across_hard_gap(self) -> None:
        # Gap of 200s between old cluster and recent talk (hard_gap=120).
        frags = [
            _frag(1_000.0, "old topic alpha", 1),
            _frag(1_005.0, "old topic beta", 1),
            _frag(1_205.0, "new topic one", 2),  # +200s from last old
            _frag(1_210.0, "new topic two", 2),
            _frag(1_215.0, "new topic three", 3),
        ]
        got = retrieve_recent_cluster(frags, hard_gap_seconds=120.0)
        self.assertEqual(
            [f.text for f in got],
            ["new topic one", "new topic two", "new topic three"],
        )

    def test_includes_continuous_talk(self) -> None:
        frags = [
            _frag(1_000.0, "a", 1),
            _frag(1_030.0, "b", 1),
            _frag(1_060.0, "c", 2),
        ]
        got = retrieve_recent_cluster(frags, hard_gap_seconds=120.0)
        self.assertEqual([f.text for f in got], ["a", "b", "c"])

    def test_max_segments(self) -> None:
        frags = [
            _frag(1_000.0, "s1", 1),
            _frag(1_010.0, "s2", 2),
            _frag(1_020.0, "s3a", 3),
            _frag(1_025.0, "s3b", 3),
        ]
        got = retrieve_recent_cluster(
            frags, hard_gap_seconds=120.0, max_segments=2
        )
        self.assertEqual([f.text for f in got], ["s2", "s3a", "s3b"])

    def test_max_chars_drops_older(self) -> None:
        frags = [
            _frag(1_000.0, "AAAA", 1),
            _frag(1_010.0, "BB", 1),
            _frag(1_020.0, "C", 1),
        ]
        got = retrieve_recent_cluster(
            frags, hard_gap_seconds=120.0, max_chars=3
        )
        # Newest "C" (1) + "BB" (2) = 3; "AAAA" would exceed.
        self.assertEqual([f.text for f in got], ["BB", "C"])

    def test_empty_buffer(self) -> None:
        self.assertEqual(
            retrieve_recent_cluster([], hard_gap_seconds=120.0),
            [],
        )


class FormatForPromptTests(unittest.TestCase):
    def test_never_exceeds_max_chars(self) -> None:
        frags = [
            _frag(1.0, "hello world", 1),
            _frag(2.0, "second line here", 1),
            _frag(3.0, "third", 2),
        ]
        for budget in (1, 5, 10, 20, 50, 1000):
            out = format_for_prompt(frags, max_chars=budget)
            self.assertLessEqual(len(out), budget, msg=f"budget={budget}")

    def test_drops_oldest_first(self) -> None:
        frags = [
            _frag(1.0, "OLD", 1),
            _frag(2.0, "NEW", 1),
        ]
        # "OLD\nNEW" is 7 chars; budget 3 keeps truncated newest only.
        out = format_for_prompt(frags, max_chars=3)
        self.assertEqual(out, "NEW")

    def test_hard_truncates_single_fragment(self) -> None:
        frags = [_frag(1.0, "abcdefghij", 1)]
        self.assertEqual(format_for_prompt(frags, max_chars=4), "abcd")

    def test_empty(self) -> None:
        self.assertEqual(format_for_prompt([], max_chars=100), "")
        self.assertEqual(
            format_for_prompt([_frag(1.0, "x", 1)], max_chars=0),
            "",
        )


class NoExternalDepsTests(unittest.TestCase):
    def test_retrieve_module_imports_are_stdlib_only(self) -> None:
        import ast
        from pathlib import Path

        path = Path(ROOT) / "context" / "retrieve.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        # Allow stdlib + in-package buffer types only.
        allowed = {"__future__", "collections", "context"}
        self.assertTrue(imported <= allowed, msg=f"unexpected imports: {imported - allowed}")
        banned_roots = {"ollama", "openai", "numpy", "torch", "requests", "httpx", "urllib"}
        self.assertTrue(imported.isdisjoint(banned_roots))


if __name__ == "__main__":
    unittest.main()
