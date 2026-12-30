"""Bounded staged publication with preflight and rollback on synchronous I/O failure.

Do not use this as a crash-consistent multi-file transaction or with concurrent
writers. Maintainers must serialize generation in a worktree. A successful
publication may still leave staging files if their subsequent cleanup fails.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile


def _resolved(path: Path) -> Path:
    try:
        return path.resolve()
    except RuntimeError as error:
        # Path.resolve reports symlink loops as RuntimeError on older Python.
        raise ValueError(f"artifact path could not be resolved: {path}") from error


def _file_identity(path: Path) -> tuple[int, int] | None:
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    return info.st_dev, info.st_ino


def require_independent_outputs(inputs: Iterable[Path], outputs: Iterable[Path], *, label: str) -> None:
    """Keep a selected file out of a replaceable product set, even via hard links.

    Check names too: a caller may preflight a not-yet-created input or output.
    Shared parent directories alone do not imply an alias.
    """
    targets = {_resolved(path) for path in outputs}
    existing = {_file_identity(target) for target in targets} - {None}
    for path in inputs:
        source = _resolved(path)
        if source in targets or (existing and _file_identity(source) in existing):
            raise ValueError(f"{label} paths must not alias selected input files")


def _matches_file(path: Path, expected: bytes) -> bool:
    """Compare exact bytes without a second full allocation for large bodies."""
    block = 1024 * 1024
    with path.open("rb") as stream, memoryview(expected) as view:
        for offset in range(0, len(view), block):
            part = view[offset:offset + block]
            if stream.read(len(part)) != part:
                return False
        return not stream.read(1)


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


def publish_products(root: Path, products: Mapping[str, bytes], *, immutable: bool = False) -> None:
    """Publish preflighted bytes, preserving unrelated files and restoring originals.

    With immutable names, reject conflicting existing bytes and reuse exact
    matches without staging a second copy. As with replacement, the caller
    must serialize writers. New files follow the given publication order.

    Snapshot the selection once and verify the complete staged set before
    installation. Stage in the nearest existing directory (the root itself
    when it exists).
    A missing output root is installed with one rename after creating its
    ancestors. If publication raises an OSError, remove new output files and
    directories and restore replaced originals. If a rollback operation also
    fails, retain the recovery directory with any surviving original backups
    and report its location; never silently discard those backups.
    """
    products = dict(products)
    root = root.absolute()
    ancestor = _existing_ancestor(root)
    targets = _paths(root, products)
    if immutable:
        for name, target in targets.items():
            if target.exists():
                if not _matches_file(target, products[name]):
                    raise ValueError(f"immutable artifact conflicts with existing bytes: {name}")
                del products[name]
        if not products:
            return
        targets = {name: targets[name] for name in products}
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
            if path.write_bytes(raw) != len(raw):
                raise OSError(f"short write for staged artifact: {name}")
        for name, raw in products.items():
            if not _matches_file(stage / name, raw):
                raise OSError(f"staged artifact bytes differ: {name}")
        if root != ancestor:
            _make_parents(root.parent, created_dirs)
            os.replace(stage, root)
        else:
            for name, target in targets.items():
                if target.is_file() and _matches_file(target, products[name]):
                    continue
                _make_parents(target.parent, created_dirs)
                if target.exists():
                    if immutable:
                        raise FileExistsError(f"immutable artifact changed during publication: {name}")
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
