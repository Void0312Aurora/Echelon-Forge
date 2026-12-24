"""Closed JSON and opaque-metadata snapshots over shared container mechanics.

Snapshots detach supported containers, not arbitrary leaves. JSON admission is
explicit: the unchecked value operation deliberately does not validate its input.
Tasking metadata retains its broader key, set and opaque-leaf behavior.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Iterable, Mapping


@dataclass(frozen=True)
class FieldFacts:
    """Exact required/unknown key differences; no owner admission policy."""

    missing: frozenset[str]
    unexpected: frozenset[Any]

    @property
    def exact(self) -> bool:
        return not self.missing and not self.unexpected


def inspect_field_keys(actual: Iterable[Any], required: Iterable[str]) -> FieldFacts:
    """Inspect admitted keys only; callers choose object types and diagnostics."""

    present = frozenset(actual)
    expected = frozenset(required)
    return FieldFacts(expected - present, present - expected)


def strict_json_equal(actual: Any, expected: Any) -> bool:
    """Compare admitted JSON values without conflating bool, int and float.

    Object key order is not equality; array order and exact scalar types are.
    This operation does not admit or normalize payloads, nor change an owner's
    numeric or typed-value equality policy.
    """
    if isinstance(actual, Mapping) and isinstance(expected, Mapping):
        return actual.keys() == expected.keys() and all(
            strict_json_equal(actual[key], expected[key]) for key in actual
        )
    if isinstance(actual, list) and isinstance(expected, list):
        return len(actual) == len(expected) and all(
            strict_json_equal(a, b) for a, b in zip(actual, expected)
        )
    return type(actual) is type(expected) and actual == expected


def describe_path(path: tuple[str, ...]) -> str:
    return ".".join(path) if path else "<root>"


def ensure_json_value(value: Any, path: tuple[str, ...] = ()) -> None:
    if isinstance(value, bool) or value is None or isinstance(value, (str, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"non-finite float at {describe_path(path)}: {value!r}")
        return
    if isinstance(value, Mapping):
        for key, child in value.items():
            if not isinstance(key, str) or not key:
                raise TypeError(f"mapping keys must be non-empty strings at {describe_path(path)}: {key!r}")
            ensure_json_value(child, path + (key,))
        return
    if isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            ensure_json_value(child, path + (f"[{index}]",))
        return
    raise TypeError(f"unsupported JSON value type at {describe_path(path)}: {type(value).__name__}")


def _walk_containers(value: Any, *, metadata: bool, frozen: bool) -> Any:
    """Traverse the two fixed profiles; no caller-supplied policy or leaf copier."""
    if isinstance(value, Mapping):
        result = {
            str(key) if metadata else key: _walk_containers(child, metadata=metadata, frozen=frozen)
            for key, child in value.items()
        }
        return MappingProxyType(result) if frozen else result
    # JSON thaw copies lists and tuples. Metadata thaw intentionally copies only
    # tuples: a raw list passed to that entry remains an opaque value, as before.
    sequences = (list, tuple) if frozen or not metadata else (tuple,)
    if isinstance(value, sequences):
        if frozen:
            return tuple(_walk_containers(child, metadata=metadata, frozen=True) for child in value)
        return [_walk_containers(child, metadata=metadata, frozen=False) for child in value]
    if metadata:
        if frozen and isinstance(value, (set, frozenset)):
            return frozenset(_walk_containers(child, metadata=True, frozen=True) for child in value)
        if not frozen and isinstance(value, frozenset):
            return [_walk_containers(child, metadata=True, frozen=False) for child in sorted(value, key=repr)]
    return value


def freeze_json_value(value: Any) -> Any:
    """Detach mappings/sequences without adding JSON admission or copying leaves."""
    return _walk_containers(value, metadata=False, frozen=True)


def freeze_json_mapping(mapping: Mapping[str, Any]) -> Mapping[str, Any]:
    """Validate the existing JSON domain, then take an immutable snapshot."""
    if not isinstance(mapping, Mapping):
        raise TypeError(f"expected a mapping, got {type(mapping).__name__}")
    ensure_json_value(mapping)
    return freeze_json_value(mapping)


def thaw_json_value(value: Any) -> Any:
    """Export detached mapping/sequence containers, retaining scalar types/order."""
    return _walk_containers(value, metadata=False, frozen=False)


def freeze_metadata(value: Any) -> Any:
    """Snapshot Tasking containers; stringify keys, freeze sets, retain leaves."""
    return _walk_containers(value, metadata=True, frozen=True)


def thaw_metadata(value: Any) -> Any:
    """Export Tasking maps/tuples and repr-ordered frozen sets; retain leaves."""
    return _walk_containers(value, metadata=True, frozen=False)
