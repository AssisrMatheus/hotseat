import unittest

from hotseat.errors import InvalidRootError
from hotseat.selection import Selection, clean


def picked(patterns: list[str], paths: list[str]) -> list[str]:
    selection = Selection(patterns)
    return [path for path in paths if selection.matches(path)]


FILES = [
    "CLAW.USR",
    "CLAW.exe",
    "Assets/level1.rez",
    "Custom/maps/a.wwd",
    "saves/slot1.sav",
    "saves/deep/slot2.sav",
    "config.ini",
]


class SelectionTests(unittest.TestCase):
    def test_no_patterns_selects_every_file(self) -> None:
        self.assertEqual(picked([], FILES), FILES)

    def test_a_bare_name_matches_at_any_depth_ignoring_case(self) -> None:
        self.assertEqual(picked(["claw.usr"], FILES), ["CLAW.USR"])
        self.assertEqual(picked(["*.sav"], FILES), ["saves/slot1.sav", "saves/deep/slot2.sav"])

    def test_a_pattern_with_a_slash_is_relative_to_the_root(self) -> None:
        self.assertEqual(picked(["saves/*.sav"], FILES), ["saves/slot1.sav"])
        self.assertEqual(picked(["/config.ini"], FILES), ["config.ini"])
        self.assertEqual(picked(["saves/**/*.sav"], FILES), ["saves/slot1.sav", "saves/deep/slot2.sav"])

    def test_a_folder_pattern_selects_everything_inside_it(self) -> None:
        self.assertEqual(picked(["saves/"], FILES), ["saves/slot1.sav", "saves/deep/slot2.sav"])
        self.assertEqual(picked(["saves"], FILES), ["saves/slot1.sav", "saves/deep/slot2.sav"])

    def test_a_leading_negation_means_everything_except(self) -> None:
        self.assertEqual(
            picked(["!Assets/", "!Custom/", "!*.exe"], FILES),
            ["CLAW.USR", "saves/slot1.sav", "saves/deep/slot2.sav", "config.ini"],
        )

    def test_the_last_matching_pattern_wins(self) -> None:
        self.assertEqual(picked(["saves/", "!saves/deep/"], FILES), ["saves/slot1.sav"])

    def test_star_stays_within_one_folder(self) -> None:
        self.assertEqual(picked(["/*.USR", "/*/*.wwd"], FILES), ["CLAW.USR"])

    def test_patterns_that_could_leave_the_root_are_refused(self) -> None:
        for bad in ["../other/*.sav", "!saves/../../x", "saves\\slot1.sav", "/", "!"]:
            with self.subTest(bad), self.assertRaises(InvalidRootError):
                clean([bad])

    def test_blank_lines_and_comments_are_dropped(self) -> None:
        self.assertEqual(clean(["  *.sav ", "", "# note"]), ["*.sav"])


if __name__ == "__main__":
    unittest.main()
