"""Portable paths and resolved-root containment for existing resource readers.

The owner chooses the root, strictly resolves the candidate, maps IO/syntax
failures, and determines file-kind admission. These facts do not admit a
resource or add a reader population.
"""
import ntpath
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
    if any(_nonportable_component(part) for part in path.parts):
        raise UnsafeResourcePath(nonportable=True)
    return path


def _nonportable_component(part: str) -> bool:
    # Reject spellings that cannot identify an ordinary file component on
    # Windows, including drive prefixes, alternate streams and trailing
    # normalization aliases. Apply this even when running on POSIX.
    if part.endswith((" ", ".")) or any(
        character in '<>:"|?*' or ord(character) < 32 for character in part
    ):
        return True
    # ntpath.isreserved is available starting with Python 3.13. Retain the
    # device-name check on the project's other supported Python versions.
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(part)
    return PureWindowsPath(part).is_reserved()


def confine_resolved_resource_path(root: Path, resolved: Path) -> Path:
    """Require an owner-selected, already strictly resolved path under the root.

    Root resolution stays strict. Its IO errors remain distinguishable from
    candidate-resolution errors, which the calling owner has already handled.
    This is a resolved-path containment check, not an atomic filesystem open.
    """
    if not resolved.is_relative_to(root.resolve(strict=True)):
        raise UnsafeResourcePath(nonportable=False)
    return resolved


def resolve_resource_child(root: Path, label: str, *, strict: bool = False) -> Path:
    """Resolve an owner-selected member using strict-child containment.

    Existing resolve-first readers retain non-strict resolution. Direct-open
    callers use strict resolution so a missing component cannot be normalized
    away. Regular-file admission and IO diagnostics remain owner policy.
    """
    try:
        candidate = (root / label).resolve(strict=strict)
        resolved_root = root.resolve(strict=strict)
    except RuntimeError as exc:
        # Python <=3.12 reports a symlink loop from resolve as RuntimeError;
        # strict direct-open callers historically handled it as an IO failure.
        if not strict:
            raise
        raise OSError(str(exc)) from exc
    if resolved_root not in candidate.parents:
        raise UnsafeResourcePath(nonportable=False)
    return candidate
