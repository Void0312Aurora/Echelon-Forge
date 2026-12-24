"""Owner-selected v1 resource occurrences over the common declaration index.

Effective occurrences are intentionally selected *before* registration:
static validation reads the last profile while projection reads the first;
individual component IDs are unique but their semantic families may repeat.
These are existing Environment policies, not alternate kernel key semantics.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from typing import TypeVar

from echelon_forge_sdk.composition.declarations import (
    Declaration,
    DeclarationError,
    DeclarationIndex,
    DeclarationKey,
)
from echelon_forge_sdk.composition.references import ExplicitReference, bind_references

_T = TypeVar("_T")


class _ResourceIndex(Mapping[str, _T]):
    """Read common declaration metadata; owner payloads remain separate."""

    def __init__(
        self,
        resources: Iterable[_T],
        *,
        kind: str,
        id_field: str,
        first: bool = False,
        consumer: DeclarationKey | None = None,
    ) -> None:
        self._payloads = tuple(resources)
        self._namespace = f"environment.{kind}"
        self._kind = kind
        self._consumer = consumer
        if consumer is not None and consumer.namespace == self._namespace:
            raise ValueError("resource consumer and target namespaces must be distinct")
        # This temporary projection selects actual owner ordinals. Replacing
        # an ordinal retains first key insertion order (v1 dict ordering).
        effective: dict[str, int] = {}
        for ordinal, resource in enumerate(self._payloads):
            resource_id = getattr(resource, id_field)
            if first:
                effective.setdefault(resource_id, ordinal)
            else:
                effective[resource_id] = ordinal
        index = DeclarationIndex()
        for resource_id, ordinal in effective.items():
            key = DeclarationKey(self._namespace, resource_id)
            index.register(Declaration(key, kind, f"{kind}[{ordinal}]", ordinal))
        self._size = len(effective)
        if consumer is not None:
            index.register(Declaration(consumer, "resource_consumer", consumer.local_id))
        self._metadata = index.snapshot()

    def __getitem__(self, resource_id: str) -> _T:
        if not isinstance(resource_id, str):
            raise KeyError(resource_id)
        record = self._metadata.find(DeclarationKey(self._namespace, resource_id))
        if record is None:
            raise KeyError(resource_id)
        return self._payloads[record.payload_index]

    def bind(self, resource_id: str, *, slot: str) -> _T | None:
        """Bind one owner-requested occurrence without exposing partial batches."""
        if self._consumer is None:
            raise RuntimeError("resource binding requires an explicit consumer key")
        report = bind_references(self._metadata, (
            ExplicitReference(
                self._consumer, slot, DeclarationKey(self._namespace, resource_id), self._kind,
            ),
        ))
        if not report.valid:
            if report.issues[0].diagnostic.code == "kernel.binding.missing_reference":
                return None
            raise RuntimeError(f"unexpected resource binding diagnostic: {report.issues[0].diagnostic.code}")
        assert report.bindings is not None
        return self._payloads[report.bindings.references[0].target.payload_index]

    def __iter__(self) -> Iterator[str]:
        return (row.key.local_id for row in self._metadata.records
                if row.key.namespace == self._namespace)

    def __len__(self) -> int:
        return self._size


def _ids_are_unique(ids: Iterable[str]) -> bool:
    """Keep aggregate/first-error policy at validator call sites."""
    index = DeclarationIndex()
    for ordinal, resource_id in enumerate(ids):
        key = DeclarationKey("environment.id", resource_id)
        try:
            index.register(Declaration(key, "id", f"id[{ordinal}]", ordinal))
        except DeclarationError:
            return False
    return True
