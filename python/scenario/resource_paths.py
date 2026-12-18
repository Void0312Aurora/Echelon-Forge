"""Portable paths and resolved-root containment for existing resource readers.

The owner chooses the root, strictly resolves the candidate, maps IO/syntax
failures, and determines file-kind admission. These facts do not admit a
resource or add a reader population.
"""
from pathlib import Path, PurePosixPath, PureWindowsPath


class UnsafeResourcePath(ValueError):
    def __init__(self, *, nonportable: bool) -> None:
        self.nonportable = nonportable
        super().__init__("resource path is not portable" if nonportable else "resource path escapes root")


def portable_resource_path(value: str) -> PurePosixPath:
    if "\\" in value:
        raise UnsafeResourcePath(nonportable=True)
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts:
        raise UnsafeResourcePath(nonportable=False)
    # A drive-qualified spelling is not a portable relative path. PurePosixPath
    # alone accepts it, while Windows joinpath can reinterpret the drive.
    if any(PureWindowsPath(part).drive for part in path.parts):
        raise UnsafeResourcePath(nonportable=True)
    return path


def confine_resolved_resource_path(root: Path, resolved: Path) -> Path:
    """Require an owner-selected, already strictly resolved path under the root.

    Root resolution stays strict. Its IO errors remain distinguishable from
    candidate-resolution errors, which the calling owner has already handled.
    This is a resolved-path containment check, not an atomic filesystem open.
    """
    if not resolved.is_relative_to(root.resolve(strict=True)):
        raise UnsafeResourcePath(nonportable=False)
    return resolved
