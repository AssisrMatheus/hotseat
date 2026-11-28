"""Puts `py_modules/` on sys.path, the way Decky does for the backend, before any test imports."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "py_modules"))
