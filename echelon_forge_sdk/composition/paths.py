"""Existing-only paths over two closed container profiles.

Owners supply already-adapted components and retain grammar, diagnostics,
cloning and container creation. Replacements check the final slot without
reading its value; lookups return the original value, including the root.
"""

from __future__ import annotations

from typing import Any, Mapping


class ExistingPathError(KeyError):
    """The selected container profile has no slot at the supplied path."""


def _walk_existing(
    root: Any,
    path: tuple[str | int, ...],
    *,
    mapping_only: bool,
    replace: bool,
    value: Any = None,
) -> Any:
    if replace and not path:
        raise ValueError("target_path must not be empty")

    current = root
    for index, component in enumerate(path):
        if not mapping_only and isinstance(component, int):
            if not isinstance(current, list) or component < 0 or component >= len(current):
                raise ExistingPathError(path)
        elif not isinstance(current, Mapping if mapping_only else dict) or component not in current:
            raise ExistingPathError(path)
        if replace and index == len(path) - 1:
            current[component] = value
            return None
        current = current[component]
    return current


def lookup_dict_list_path(root: Any, path: tuple[str | int, ...]) -> Any:
    """Look up normalized string/dict and integer/list components, without copying."""
    return _walk_existing(root, path, mapping_only=False, replace=False)


def replace_dict_list_path(root: Any, path: tuple[str | int, ...], value: Any) -> None:
    """Replace an existing dict/list slot in place; never create or clone a value."""
    _walk_existing(root, path, mapping_only=False, replace=True, value=value)


def lookup_mapping_path(root: Any, path: tuple[str, ...]) -> Any:
    """Look up owner-split mapping keys, including read-only Mapping snapshots."""
    return _walk_existing(root, path, mapping_only=True, replace=False)


def replace_mapping_path(root: Any, path: tuple[str, ...], value: Any) -> None:
    """Replace an existing mapping slot without reading it or admitting lists."""
    _walk_existing(root, path, mapping_only=True, replace=True, value=value)
