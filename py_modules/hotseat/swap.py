"""Replacing a game's live save roots with a profile's copy from the vault.

The order of operations is the safety argument, so it lives in one place:

1. The caller has already committed the current live files to the vault under their owner and
   checked them (`Engine.snapshot`, invariant S1).
2. Each live root is *moved* into a quarantine folder, never deleted (S4). A root with file
   patterns (`hotseat.selection`) moves only its selected files; the rest of the folder is never
   touched.
3. The target profile's copy is copied from the vault into each root and checked byte for byte.
4. If anything in 2–3 fails, roots are put back exactly as they were, and SwapFailedError is raised.

Quarantine folders are pruned only after a later swap of the same game succeeds, keeping the most
recent `QUARANTINE_KEEP`.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from .errors import SwapFailedError, VerificationError
from .fsops import copy_selected, move_file, move_tree, remove_tree, tree_digests, tree_files
from .selection import Selection
from .vault import Vault, root_key

logger = logging.getLogger("hotseat")

QUARANTINE_KEEP = 3


def quarantine_dir(data_dir: Path, app_id: str) -> Path:
    return data_dir / "quarantine" / app_id


def selection_for(filters: Mapping[str, Sequence[str]] | None, root: str) -> Selection:
    return Selection((filters or {}).get(root, ()))


@dataclass
class _Root:
    path: Path
    selection: Selection
    existed: bool
    # Whole-folder roots: whether the folder went to quarantine. Filtered roots: the files that did.
    moved_whole: bool = False
    moved_files: list[str] = field(default_factory=list)


def replace_live(
    vault: Vault,
    data_dir: Path,
    app_id: str,
    roots: list[str],
    target_profile: str,
    filters: Mapping[str, Sequence[str]] | None = None,
) -> Path:
    """Swap the live roots for `target_profile`'s vault copy. Returns the quarantine folder used."""
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns() % 1_000_000:06d}"
    quarantine = quarantine_dir(data_dir, app_id) / stamp
    source = vault.profile_dir(app_id, target_profile)
    states = [
        _Root(Path(root), selection_for(filters, root), Path(root).exists() or Path(root).is_symlink())
        for root in roots
    ]
    copying = False
    try:
        for state in states:
            held = quarantine / root_key(str(state.path))
            if not state.existed:
                continue
            if state.selection.everything:
                move_tree(state.path, held)
                state.moved_whole = True
            else:
                for relative in tree_files(state.path, state.selection):
                    move_file(state.path / relative, held / relative)
                    state.moved_files.append(relative)
        copying = True
        for state in states:
            copy_selected(source / root_key(str(state.path)), state.path, state.selection)
        for state in states:
            stored = source / root_key(str(state.path))
            if tree_digests(state.path, state.selection) != tree_digests(stored, state.selection):
                raise VerificationError(f"{state.path} doesn't match the vault copy after the swap")
    except Exception as error:
        _put_back(states, quarantine, copying)
        raise SwapFailedError(
            "The swap failed and your previous save files were put back. Nothing was lost."
        ) from error
    # Once verified, the live swap is complete. Reporting a cleanup failure as a failed
    # swap would roll back vault ownership while leaving the new files on disk.
    try:
        prune_quarantine(data_dir, app_id)
    except OSError:
        logger.warning("Could not prune quarantine for %s", app_id, exc_info=True)
    return quarantine


def _put_back(states: list[_Root], quarantine: Path, copying: bool) -> None:
    for state in states:
        held = quarantine / root_key(str(state.path))
        if state.selection.everything:
            if state.moved_whole:
                # Whatever is in the root now is a vault copy; the original is in quarantine.
                remove_tree(state.path)
                move_tree(held, state.path)
            elif not state.existed:
                remove_tree(state.path)
            # A root that existed but wasn't moved was never touched.
            continue
        if not state.existed:
            remove_tree(state.path)
            continue
        if copying:
            # Every original selected file left before copying began, so the selected files in
            # the root now are all vault copies.
            for relative in tree_files(state.path, state.selection):
                (state.path / relative).unlink()
        for relative in state.moved_files:
            move_file(held / relative, state.path / relative)

def prune_quarantine(data_dir: Path, app_id: str) -> None:
    folder = quarantine_dir(data_dir, app_id)
    if not folder.is_dir():
        return
    entries = sorted((entry for entry in folder.iterdir() if entry.is_dir()), key=lambda entry: entry.name)
    for old in entries[:-QUARANTINE_KEEP]:
        logger.info("pruning quarantine %s", old)
        remove_tree(old)
