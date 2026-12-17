"""Portable lexical path facts for existing Environment resource readers.

The owner still chooses the selected root, performs strict resolution and
maps IO/syntax failures into its existing diagnostics. These facts do not
admit a resource or add a reader population.
"""
from pathlib import PurePosixPath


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
    return path
