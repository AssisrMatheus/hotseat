"""Replacing a game's live save roots with a profile's copy from the vault.

The order of operations is the safety argument, so it lives in one place:

1. The caller has already committed the current live files to the vault under their owner and
   checked them (`Engine.snapshot`, invariant S1).
2. Each live root is *moved* into a quarantine folder, never deleted (S4).
3. The target profile's copy is copied from the vault into each root and checked byte for byte.
4. If anything in 2–3 fails, roots are put back exactly as they were, and SwapFailedError is raised.

Quarantine folders are pruned only after a later swap of the same game succeeds, keeping the most
recent `QUARANTINE_KEEP`.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from .errors import SwapFailedError, VerificationError
from .fsops import copy_tree, move_tree, remove_tree, tree_digests
from .vault import Vault, root_key

logger = logging.getLogger("hotseat")

QUARANTINE_KEEP = 3


def quarantine_dir(data_dir: Path, app_id: str) -> Path:
    return data_dir / "quarantine" / app_id


def replace_live(vault: Vault, data_dir: Path, app_id: str, roots: list[str], target_profile: str) -> Path:
    """Swap the live roots for `target_profile`'s vault copy. Returns the quarantine folder used."""
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns() % 1_000_000:06d}"
    quarantine = quarantine_dir(data_dir, app_id) / stamp
    source = vault.profile_dir(app_id, target_profile)
    existed = {root: Path(root).exists() or Path(root).is_symlink() for root in roots}
    moved: list[str] = []
    try:
        for root in roots:
            if existed[root]:
                move_tree(Path(root), quarantine / root_key(root))
                moved.append(root)
        for root in roots:
            copy_tree(source / root_key(root), Path(root))
        for root in roots:
            if tree_digests(Path(root)) != tree_digests(source / root_key(root)):
                raise VerificationError(f"{root} doesn't match the vault copy after the swap")
    except Exception as error:
        _put_back(roots, existed, moved, quarantine)
        raise SwapFailedError(
            "The swap failed and your previous save files were put back. Nothing was lost."
        ) from error
    prune_quarantine(data_dir, app_id)
    return quarantine


def _put_back(roots: list[str], existed: dict[str, bool], moved: list[str], quarantine: Path) -> None:
    for root in roots:
        if root in moved:
            # Whatever is in the root now is a vault copy; the original is in quarantine.
            remove_tree(Path(root))
            move_tree(quarantine / root_key(root), Path(root))
        elif not existed[root]:
            remove_tree(Path(root))
        # A root that existed but wasn't moved was never touched.


def prune_quarantine(data_dir: Path, app_id: str) -> None:
    folder = quarantine_dir(data_dir, app_id)
    if not folder.is_dir():
        return
    entries = sorted((entry for entry in folder.iterdir() if entry.is_dir()), key=lambda entry: entry.name)
    for old in entries[:-QUARANTINE_KEEP]:
        logger.info("pruning quarantine %s", old)
        remove_tree(old)
