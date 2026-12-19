"""Canonical version is a normal release number."""

from __future__ import annotations

import unittest

from version import __version__, format_version, parse_version


class CanonicalVersionTests(unittest.TestCase):
    def test_current_is_normal_release(self) -> None:
        self.assertEqual(__version__, "0.0.138")
        self.assertEqual(format_version(), "v0.0.138")
        self.assertEqual(parse_version()[3], "")

    def test_parser_still_accepts_legacy_suffix(self) -> None:
        self.assertEqual(parse_version("v0.0.118-fork"), (0, 0, 118, "fork"))
