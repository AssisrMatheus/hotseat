"""Minimal reader for Valve's text KeyValues format (libraryfolders.vdf, loginusers.vdf).

Only what Hotseat reads: quoted keys and values, nested blocks, `//` comments. Binary VDF
(appinfo.vdf, shortcuts.vdf) is out of scope.
"""

from __future__ import annotations

from typing import Union

VdfValue = Union[str, "VdfDict"]
VdfDict = dict[str, VdfValue]


def _tokens(text: str) -> list[str]:
    tokens: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char.isspace():
            index += 1
        elif text.startswith("//", index):
            newline = text.find("\n", index)
            index = length if newline == -1 else newline + 1
        elif char in "{}":
            tokens.append(char)
            index += 1
        elif char == '"':
            index += 1
            chunk: list[str] = []
            while index < length and text[index] != '"':
                if text[index] == "\\" and index + 1 < length:
                    index += 1
                    chunk.append({"n": "\n", "t": "\t"}.get(text[index], text[index]))
                else:
                    chunk.append(text[index])
                index += 1
            tokens.append('"' + "".join(chunk))
            index += 1
        else:
            start = index
            while index < length and not text[index].isspace() and text[index] not in '{}"':
                index += 1
            tokens.append('"' + text[start:index])
    return tokens


def loads(text: str) -> VdfDict:
    """Parse text VDF. Keys are lower-cased, since Steam's own files aren't consistent about case."""
    tokens = _tokens(text)
    root: VdfDict = {}
    stack: list[VdfDict] = [root]
    pending_key: str | None = None
    for token in tokens:
        if token == "{":
            child: VdfDict = {}
            stack[-1][pending_key or ""] = child
            stack.append(child)
            pending_key = None
        elif token == "}":
            if len(stack) > 1:
                stack.pop()
            pending_key = None
        elif pending_key is None:
            pending_key = token[1:].lower()
        else:
            stack[-1][pending_key] = token[1:]
            pending_key = None
    return root
