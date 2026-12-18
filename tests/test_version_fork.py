import unittest

from version import __version__, format_version, parse_version, version_tuple


class VersionForkTests(unittest.TestCase):
    def test_current_is_fork_and_bumped(self) -> None:
        self.assertEqual(__version__, "0.0.132-fork")
        self.assertEqual(format_version(), "v0.0.132-fork")
        self.assertEqual(version_tuple(), (0, 0, 132))
        self.assertEqual(parse_version()[3], "fork")

    def test_plain_release_still_parses(self) -> None:
        self.assertEqual(parse_version("0.0.118"), (0, 0, 118, ""))
        self.assertEqual(parse_version("v0.0.118-fork"), (0, 0, 118, "fork"))


if __name__ == "__main__":
    unittest.main()
