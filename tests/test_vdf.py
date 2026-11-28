from __future__ import annotations

import unittest

from hotseat import vdf


class VdfTests(unittest.TestCase):
    def test_nested_blocks_comments_and_escapes(self) -> None:
        text = '"LibraryFolders"\n{\n // comment\n "0"\n {\n  "path" "/a \\"b\\""\n  "apps" { "10" "1" }\n }\n}\n'
        parsed = vdf.loads(text)
        self.assertEqual(parsed, {"libraryfolders": {"0": {"path": '/a "b"', "apps": {"10": "1"}}}})
