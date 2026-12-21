"""Domain errors. `main.py` maps them to `{"error": name, "message": ...}` for the frontend."""

from __future__ import annotations


class HotseatError(Exception):
    """Base class. `name` is the stable identifier the frontend branches on."""

    name = "HotseatError"


class GameRunningError(HotseatError):
    """Invariant S2: saves are never swapped while the game runs."""

    name = "GameRunningError"


class GameNotManagedError(HotseatError):
    """The game has no confirmed save roots yet (invariant S3)."""

    name = "GameNotManagedError"


class ProfileNotFoundError(HotseatError):
    name = "ProfileNotFoundError"


class InvalidProfileError(HotseatError):
    name = "InvalidProfileError"


class InvalidRootError(HotseatError):
    """A path that can't be a save root: too broad, outside the allowed places, or inside our data."""

    name = "InvalidRootError"


class NoSavesError(HotseatError):
    """No selected files to transfer from the chosen profile."""

    name = "NoSavesError"


class VaultError(HotseatError):
    """A git operation on the vault failed."""

    name = "VaultError"


class VerificationError(HotseatError):
    """Copied bytes don't match the source. Invariant S1: nothing live is removed after this."""

    name = "VerificationError"


class SwapFailedError(HotseatError):
    """A swap failed part-way and the previous live files were put back (invariant S4)."""

    name = "SwapFailedError"


class DiscoveryError(HotseatError):
    """A discovery source (Ludusavi, an agent) failed or returned something unusable."""

    name = "DiscoveryError"


class StateLockedError(HotseatError):
    """Another Hotseat process (the Decky backend or the launch wrapper) holds the lock."""

    name = "StateLockedError"
