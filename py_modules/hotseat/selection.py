"""Which files inside a save root are saves: an ordered list of gitignore-style patterns.

Some games keep their saves loose in a folder full of other files (Captain Claw writes `CLAW.USR`
next to `CLAW.exe`, in a 14,000-file install). A root can carry patterns so the vault and the swap
touch only the matching files; everything else in the folder is never read, moved or written.

The syntax is gitignore's, read the other way round: a pattern *selects* files.

- No patterns: every file in the root (the default).
- `CLAW.USR`, `*.sav`: a pattern without a slash matches a file or folder name at any depth.
- `saves/slot1.dat`, `/profile.dat`: a pattern with a slash is relative to the root.
- `*` and `?` stay within one path segment; `**` crosses folders (`**/*.sav`, `Saves/**`).
- A pattern that matches a folder selects everything inside it; `Saves/` matches folders only.
- `!pattern` deselects. The last pattern that matches a file decides. When the first pattern is a
  `!`, everything starts selected, so `!Assets/` alone means "the whole folder except Assets".
- Matching ignores case: these are mostly Windows games, and Wine looks files up case-blind.
- Blank lines and lines starting with `#` are ignored.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

from .errors import InvalidRootError

MAX_PATTERNS = 64
MAX_PATTERN_LENGTH = 300


@dataclass(frozen=True)
class _Rule:
    regex: re.Pattern[str]
    negated: bool
    dirs_only: bool


def _translate(glob: str) -> str:
    """A glob (already stripped of `!`, leading `/` and trailing `/`) as a regex body."""
    out: list[str] = []
    i = 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif glob.startswith("**", i):
            out.append(".*")
            i += 2
        elif glob[i] == "*":
            out.append("[^/]*")
            i += 1
        elif glob[i] == "?":
            out.append("[^/]")
            i += 1
        elif glob[i] == "[" and (end := glob.find("]", i + 2)) != -1:
            body = glob[i + 1 : end]
            if body.startswith("!"):
                body = "^" + body[1:]
            out.append("[" + body.replace("\\", "\\\\") + "]")
            i = end + 1
        else:
            out.append(re.escape(glob[i]))
            i += 1
    return "".join(out)


def clean(patterns: Sequence[str]) -> list[str]:
    """The patterns as stored: trimmed, blanks and comments dropped. Raises InvalidRootError for a
    pattern that could reach outside the root or is too long, so a bad one is never saved."""
    kept: list[str] = []
    for raw in patterns:
        pattern = raw.strip()
        if not pattern or pattern.startswith("#"):
            continue
        if len(pattern) > MAX_PATTERN_LENGTH:
            raise InvalidRootError(f"The pattern {pattern[:40]}… is too long.")
        body = pattern.removeprefix("!")
        if ".." in PurePosixPath(body.strip("/")).parts or "\\" in body:
            raise InvalidRootError(f"The pattern {pattern} must stay inside the folder and use / between folders.")
        if body.strip("/") == "":
            raise InvalidRootError(f"The pattern {pattern} doesn't name any file.")
        kept.append(pattern)
    if len(kept) > MAX_PATTERNS:
        raise InvalidRootError(f"Use at most {MAX_PATTERNS} patterns per folder.")
    return kept


class Selection:
    """Decides whether a path relative to a save root is part of the save."""

    def __init__(self, patterns: Sequence[str] = ()) -> None:
        self.patterns = clean(patterns)
        self._rules: list[_Rule] = []
        for pattern in self.patterns:
            negated = pattern.startswith("!")
            body = pattern.removeprefix("!")
            dirs_only = body.endswith("/")
            body = body.rstrip("/")
            # Any slash left (leading or inside) ties the pattern to the root, as in gitignore.
            anchored = "/" in body
            body = body.lstrip("/")
            prefix = "" if anchored else "(?:.*/)?"
            regex = re.compile(prefix + _translate(body), re.IGNORECASE)
            self._rules.append(_Rule(regex=regex, negated=negated, dirs_only=dirs_only))
        self._start = bool(self._rules) and self._rules[0].negated

    @property
    def everything(self) -> bool:
        return not self._rules

    def matches(self, relative: str) -> bool:
        """Whether the file at `relative` (a `/`-separated path under the root) is selected."""
        if not self._rules:
            return True
        parts = relative.split("/")
        # A pattern that matches any folder above the file selects the file too (gitignore).
        folders = ["/".join(parts[:i]) for i in range(1, len(parts))]
        selected = self._start
        for rule in self._rules:
            hit = any(rule.regex.fullmatch(folder) for folder in folders)
            if not hit and not rule.dirs_only:
                hit = rule.regex.fullmatch(relative) is not None
            if hit:
                selected = not rule.negated
        return selected


EVERYTHING = Selection()
