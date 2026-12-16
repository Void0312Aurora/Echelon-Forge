"""Exact declaration metadata and owner ordinals, without payload or factory storage.

Python names retain their owner's admitted string domain. Native's nonempty
UTF-8/no-NUL names define the tested intersection, not a Python path grammar.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping, TypeVar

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
