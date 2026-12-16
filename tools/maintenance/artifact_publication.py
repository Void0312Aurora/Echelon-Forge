"""Bounded staged publication with preflight and rollback on synchronous I/O failure.

Do not use this as a crash-consistent multi-file transaction or with concurrent
writers. Maintainers must serialize generation in a worktree. A successful
publication may still leave staging files if their subsequent cleanup fails.
"""
from __future__ import annotations

import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
from typing import Mapping


def _mode(path: Path) -> int | None:
    """Inspect the node itself, never following a symbolic link."""
    try:
        return path.lstat().st_mode
    except FileNotFoundError:
        return None


def _existing_directory(path: Path) -> bool:
    mode = _mode(path)
    if mode is None:
        return False
    if not stat.S_ISDIR(mode):
        raise ValueError(f"artifact directory is not a real directory: {path}")
    return True


def _existing_ancestor(root: Path) -> Path:
    """Check every output-root component, finding a directory for staging."""
    if ".." in root.parts:
        raise ValueError("output path must not contain '..'")
    ancestor = Path(root.anchor)
    for directory in (*reversed(root.parents), root):
        if not _existing_directory(directory):
            break
        ancestor = directory
    return ancestor


def _paths(root: Path, products: Mapping[str, bytes]) -> dict[str, Path]:
    result = {}
    relative_paths: set[PurePosixPath] = set()
    for name, data in products.items():
        if not isinstance(name, str):
            raise TypeError("artifact path must be a string")
        relative = PurePosixPath(name)
        if (relative.is_absolute() or not relative.parts or relative.as_posix() != name
                or ".." in relative.parts or "\\" in name or ":" in name or "\0" in name):
            raise ValueError(f"unsafe artifact path: {name!r}")
        if not isinstance(data, bytes):
            raise TypeError(f"artifact must be raw bytes: {name}")
        target = root.joinpath(*relative.parts)
        relative_paths.add(relative)
        result[name] = target
    if len(set(result.values())) != len(result):
        raise ValueError("duplicate artifact destination")
    for relative in relative_paths:
        if any(parent in relative_paths for parent in relative.parents):
            raise ValueError(f"artifact destination conflicts with a parent path: {relative}")

    for name, target in result.items():
        # Check directories from root outward before inspecting the leaf; a
        # dangling symlink or non-directory in the chain must fail preflight.
        for parent in reversed(target.parents):
            if parent != root and parent.is_relative_to(root):
                if not _existing_directory(parent):
                    break
        mode = _mode(target)
        if mode is not None and not stat.S_ISREG(mode):
            raise ValueError(f"artifact destination is not a regular file: {name}")
    return result


def _make_parents(directory: Path, created_dirs: list[Path]) -> None:
    missing = []
    while not _existing_directory(directory):
        missing.append(directory)
        directory = directory.parent
    for path in reversed(missing):
        path.mkdir()
        created_dirs.append(path)


def _rollback(
    targets: Mapping[str, Path], backup: Path, moved: list[str], published: list[str],
    created_dirs: list[Path],
) -> list[OSError]:
    """Try every independent restoration even if another restoration fails."""
    failures = []
    replaced = set(moved)
    for name in reversed(published):
        if name not in replaced:
            try:
                targets[name].unlink()
            except OSError as error:
                failures.append(error)
    for name in reversed(moved):
        try:
            os.replace(backup / name, targets[name])
        except OSError as error:
            failures.append(error)
    for directory in reversed(created_dirs):
        try:
            directory.rmdir()
        except OSError as error:
            failures.append(error)
    return failures


def publish_products(root: Path, products: Mapping[str, bytes]) -> None:
    """Publish preflighted bytes, preserving unrelated files and restoring originals.

    Stage in the nearest existing directory (the root itself when it exists).
    A missing output root is installed with one rename after creating its
    ancestors. If publication raises an OSError, remove new output files and
    directories and restore replaced originals. If a rollback operation also
    fails, retain the recovery directory with any surviving original backups
    and report its location; never silently discard those backups.
    """
    root = root.absolute()
    ancestor = _existing_ancestor(root)
    targets = _paths(root, products)
    temporary = Path(tempfile.mkdtemp(prefix=".runtime-artifacts-", dir=ancestor))
    stage = temporary / "stage"
    backup = temporary / "backup"
    moved: list[str] = []
    published: list[str] = []
    created_dirs: list[Path] = []
    try:
        stage.mkdir()
        backup.mkdir()
        for name, raw in products.items():
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        if root != ancestor:
            _make_parents(root.parent, created_dirs)
            os.replace(stage, root)
        else:
            for name, target in targets.items():
                if target.is_file() and target.read_bytes() == products[name]:
                    continue
                _make_parents(target.parent, created_dirs)
                if target.exists():
                    old = backup / name
                    old.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(target, old)
                    moved.append(name)
                os.replace(stage / name, target)
                published.append(name)
    except OSError as error:
        failures = _rollback(targets, backup, moved, published, created_dirs)
        if failures:
            detail = "; ".join(str(failure) for failure in failures)
            raise OSError(
                f"artifact publication failed ({error}); rollback incomplete ({detail}); "
                f"recovery directory retained at {temporary}"
            ) from error
        try:
            shutil.rmtree(temporary)
        except OSError as cleanup_error:
            raise OSError(
                f"artifact publication failed ({error}); outputs restored; "
                f"staging cleanup failed at {temporary}: {cleanup_error}"
            ) from error
        raise
    else:
        try:
            shutil.rmtree(temporary)
        except OSError as error:
            raise OSError(f"artifact publication completed; staging cleanup failed at {temporary}: {error}") from error
