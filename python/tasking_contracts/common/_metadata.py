"""Internal immutable snapshots of ordinary metadata containers."""

from __future__ import annotations

from types import MappingProxyType
from typing import Any, Mapping


def freeze_metadata(value: Any) -> Any:
    """Take an immutable snapshot of ordinary metadata containers."""
    if isinstance(value, Mapping):
        return MappingProxyType({str(key): freeze_metadata(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(freeze_metadata(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(freeze_metadata(item) for item in value)
    return value
