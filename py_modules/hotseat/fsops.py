"""File operations the swap engine builds on: hashing, copying, moving and comparing trees.

Symlinks inside a save root are copied as symlinks, never followed: following one could copy, or
later replace, files outside the confirmed root (invariant S3).
"""

from __future__ import annotations

import errno
import hashlib
import os
import shutil
from pathlib import Path

from .selection import EVERYTHING, Selection

HASH_CHUNK_BYTES = 1024 * 1024


def file_digest(path: Path) -> str:
    """SHA-256 of a regular file, or of the link target for a symlink."""
    if path.is_symlink():
        return "link:" + os.readlink(path)
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(HASH_CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tree_files(root: Path, selection: Selection = EVERYTHING) -> list[str]:
    """`/`-separated relative paths of the selected files and symlinks under `root`. Symlinked
    folders count as files and are never entered."""
    if not root.is_dir() or root.is_symlink():
        return []
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(dirpath)
        for name in list(dirnames):
            if (base / name).is_symlink():
                dirnames.remove(name)
                filenames.append(name)
        for name in filenames:
            relative = (base / name).relative_to(root).as_posix()
            if selection.matches(relative):
                found.append(relative)
    return found


def tree_digests(root: Path, selection: Selection = EVERYTHING) -> dict[str, str]:
    """Relative path → digest for every selected file and symlink under `root`. Empty if `root`
    is missing."""
    if not selection.everything:
        return {relative: file_digest(root / relative) for relative in tree_files(root, selection)}
    if not root.exists() and not root.is_symlink():
        return {}
    result: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(dirpath)
        # os.walk lists symlinked directories under dirnames; record them as links, don't descend.
        for name in list(dirnames):
            if (base / name).is_symlink():
                dirnames.remove(name)
                filenames.append(name)
        for name in filenames:
            full = base / name
            result[str(full.relative_to(root))] = file_digest(full)
    return result


def copy_tree(source: Path, destination: Path) -> None:
    """Copy `source` into `destination` (created if needed), preserving symlinks and mtimes."""
    destination.mkdir(parents=True, exist_ok=True)
    if source.exists():
        shutil.copytree(source, destination, symlinks=True, dirs_exist_ok=True)


def copy_selected(source: Path, destination: Path, selection: Selection) -> None:
    """Copy only the selected files of `source` into `destination`, keeping their relative paths,
    symlinks and mtimes. With no patterns this is `copy_tree`."""
    if selection.everything:
        copy_tree(source, destination)
        return
    destination.mkdir(parents=True, exist_ok=True)
    for relative in tree_files(source, selection):
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / relative, target, follow_symlinks=False)


def move_file(source: Path, destination: Path) -> None:
    """Move one file or symlink, falling back to copy + verify + delete across filesystems."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.replace(source, destination)
        return
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
    shutil.copy2(source, destination, follow_symlinks=False)
    if file_digest(source) != file_digest(destination):
        destination.unlink()
        raise OSError(f"copy of {source} to {destination} did not verify")
    source.unlink()


def remove_tree(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.exists():
        shutil.rmtree(path)


def move_tree(source: Path, destination: Path) -> None:
    """Move a directory, falling back to copy + verify + delete across filesystems.

    Saves on an SD card library sit on a different filesystem from the quarantine folder, where
    `os.replace` fails with EXDEV.
    """
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.replace(source, destination)
        return
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
    copy_tree(source, destination)
    if tree_digests(source) != tree_digests(destination):
        remove_tree(destination)
        raise OSError(f"copy of {source} to {destination} did not verify")
    remove_tree(source)


def is_within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False
