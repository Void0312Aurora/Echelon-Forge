"""Exact declaration metadata and owner ordinals, without payload or factory storage.

Python names retain their owner's admitted string domain. Native's nonempty
UTF-8/no-NUL names define the tested intersection, not a Python path grammar.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Callable, Iterable, Mapping, TypeVar

from .diagnostics import Diagnostic

_K = TypeVar("_K")
_V = TypeVar("_V")


def _insert_unique(entries: dict[_K, _V], key: _K, value: _V) -> bool:
    """Insert without replacing an existing key; owners format duplicate errors."""
    if key in entries:
        return False
    entries[key] = value
    return True


def _lookup(entries: Mapping[_K, _V], key: _K) -> _V:
    """Retain ordinary mapping lookup, including its missing-key exception."""
    return entries[key]


def _text(value: str, field_name: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string")


@dataclass(frozen=True)
class DeclarationKey:
    namespace: str
    local_id: str
    exact_version: str | None = None

    def __post_init__(self) -> None:
        _text(self.namespace, "namespace")
        _text(self.local_id, "local_id")
        if self.exact_version is not None:
            _text(self.exact_version, "exact_version")


@dataclass(frozen=True)
class ContentPin:
    profile: str
    digest: str

    def __post_init__(self) -> None:
        _text(self.profile, "profile")
        _text(self.digest, "digest")


@dataclass(frozen=True)
class Declaration:
    key: DeclarationKey
    kind: str
    owner_ref: str
    payload_index: int = 0
    content_pin: ContentPin | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.key, DeclarationKey):
            raise TypeError("key must be a DeclarationKey")
        _text(self.kind, "kind")
        _text(self.owner_ref, "owner_ref")
        if not isinstance(self.payload_index, int) or isinstance(self.payload_index, bool):
            raise TypeError("payload_index must be an integer ordinal")
        if self.payload_index < 0:
            raise ValueError("payload_index must be nonnegative")
        if self.content_pin is not None and not isinstance(self.content_pin, ContentPin):
            raise TypeError("content_pin must be a ContentPin or None")


def _key_label(key: DeclarationKey) -> str:
    version = "<unversioned>" if key.exact_version is None else key.exact_version
    return f"{key.namespace}:{key.local_id}@{version}"


class DeclarationError(ValueError):
    def __init__(self, diagnostic: Diagnostic):
        self.diagnostic = diagnostic
        super().__init__(f"{diagnostic.code}@{diagnostic.path}: {diagnostic.detail}")


class DeclarationUnionConflict(DeclarationError):
    """An explicit owned-union cannot coalesce these two source declarations."""

    def __init__(self, previous: Declaration, attempted: Declaration):
        self.previous = previous
        self.attempted = attempted
        super().__init__(Diagnostic(
            "kernel.declaration.union_conflict", "$.declaration.key", _key_label(attempted.key),
            f"incompatible declarations by {previous.owner_ref} and {attempted.owner_ref}",
        ))


def _duplicate(record: Declaration, previous: Declaration) -> DeclarationError:
    return DeclarationError(Diagnostic(
        "kernel.declaration.duplicate", "$.declaration.key", _key_label(record.key),
        f"exact key already declared by {previous.owner_ref}; attempted owner {record.owner_ref}",
    ))


@dataclass(frozen=True)
class FrozenDeclarations:
    records: tuple[Declaration, ...]
    _lookup: Mapping[DeclarationKey, Declaration] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        records = tuple(self.records)
        lookup: dict[DeclarationKey, Declaration] = {}
        for record in records:
            if not isinstance(record, Declaration):
                raise TypeError("records must contain Declaration metadata")
            if not _insert_unique(lookup, record.key, record):
                raise _duplicate(record, _lookup(lookup, record.key))
        object.__setattr__(self, "records", records)
        object.__setattr__(self, "_lookup", MappingProxyType(lookup))

    def find(self, key: DeclarationKey) -> Declaration | None:
        return self._lookup.get(key)


class DeclarationIndex:
    """Append-only structural builder; snapshots never close later registration."""

    def __init__(self) -> None:
        self._records: dict[DeclarationKey, Declaration] = {}

    @property
    def records(self) -> tuple[Declaration, ...]:
        return tuple(self._records.values())

    def find(self, key: DeclarationKey) -> Declaration | None:
        return self._records.get(key)

    def register(self, record: Declaration) -> None:
        if not isinstance(record, Declaration):
            raise TypeError("record must be Declaration metadata")
        if not _insert_unique(self._records, record.key, record):
            raise _duplicate(record, _lookup(self._records, record.key))

    def snapshot(self) -> FrozenDeclarations:
        return FrozenDeclarations(self.records)


def union_owned_declarations(
    sources: Iterable[FrozenDeclarations],
    *,
    payloads_equivalent: Callable[[int, int], bool],
) -> tuple[tuple[Declaration, ...], ...]:
    """Group explicit equal-owner declarations from internally unique sources.

    Groups and records retain first-key and source order, respectively. The
    owner supplies synchronous equivalence of its separately held payloads;
    equal pins alone are insufficient. No arbitrary payload or comparison
    callable is retained, and strict registration still rejects all duplicates.
    """
    groups: dict[DeclarationKey, list[Declaration]] = {}
    for source in sources:
        if not isinstance(source, FrozenDeclarations):
            raise TypeError("owned union requires internally unique declaration snapshots")
        for record in source.records:
            group = groups.get(record.key)
            if group is None:
                groups[record.key] = [record]
                continue
            previous = group[-1]
            if (
                previous.kind != record.kind
                or previous.owner_ref != record.owner_ref
                or previous.content_pin != record.content_pin
                or not payloads_equivalent(previous.payload_index, record.payload_index)
            ):
                raise DeclarationUnionConflict(previous, record)
            group.append(record)
    return tuple(tuple(group) for group in groups.values())
