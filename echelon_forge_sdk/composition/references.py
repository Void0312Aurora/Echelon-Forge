"""Ordered exact-reference binding and optional explicit slot coverage.

References are not graph edges or permissions. Results carry immutable target
metadata and owner ordinals; a failed batch exposes no usable partial bindings.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from .declarations import (
    ContentPin, Declaration, DeclarationError, DeclarationIndex, DeclarationKey,
    FrozenDeclarations, _duplicate, _key_label, _text,
)
from .diagnostics import Diagnostic


@dataclass(frozen=True)
class ExplicitReference:
    consumer: DeclarationKey
    slot: str
    target: DeclarationKey
    expected_kind: str
    expected_content_pin: ContentPin | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.consumer, DeclarationKey) or not isinstance(self.target, DeclarationKey):
            raise TypeError("consumer and target must be DeclarationKey values")
        _text(self.slot, "slot")
        _text(self.expected_kind, "expected_kind")
        if self.expected_content_pin is not None and not isinstance(self.expected_content_pin, ContentPin):
            raise TypeError("expected_content_pin must be a ContentPin or None")


@dataclass(frozen=True)
class RequiredSlots:
    consumer: DeclarationKey
    slots: tuple[str, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.consumer, DeclarationKey):
            raise TypeError("consumer must be a DeclarationKey")
        slots = tuple(self.slots)
        for slot in slots:
            _text(slot, "slot")
        object.__setattr__(self, "slots", slots)


@dataclass(frozen=True)
class BindingIssue:
    diagnostic: Diagnostic
    consumer: DeclarationKey
    slot: str
    target: DeclarationKey | None
    source: str
    source_ordinal: int
    slot_ordinal: int | None = None


@dataclass(frozen=True)
class BoundReference:
    consumer: DeclarationKey
    slot: str
    target: Declaration
    source_ordinal: int


@dataclass(frozen=True)
class FrozenBindings:
    references: tuple[BoundReference, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "references", tuple(self.references))

    def find(self, consumer: DeclarationKey, slot: str) -> BoundReference | None:
        return next((row for row in self.references if row.consumer == consumer and row.slot == slot), None)


@dataclass(frozen=True)
class BindingReport:
    bindings: FrozenBindings | None
    issues: tuple[BindingIssue, ...]

    @property
    def valid(self) -> bool:
        return self.bindings is not None and not self.issues


def _version_order(record: Declaration) -> tuple[bool, str]:
    version = record.key.exact_version
    return version is not None, "" if version is None else version


def _analyze_bindings(
    declarations: Mapping[DeclarationKey, Declaration],
    references: Iterable[ExplicitReference],
    required_slots: Iterable[RequiredSlots] | None,
    *,
    pending: DeclarationKey | None = None,
) -> BindingReport:
    required = () if required_slots is None else tuple(required_slots)
    coverage: dict[DeclarationKey, int] = {}
    for ordinal, row in enumerate(required):
        coverage.setdefault(row.consumer, ordinal)
    seen: dict[DeclarationKey, set[str]] = {}
    bound: list[BoundReference] = []
    issues: list[BindingIssue] = []

    for ordinal, ref in enumerate(references):
        path = f"$.references[{ordinal}]"
        issue_begin = len(issues)

        def fail(code: str, field: str, detail: str) -> None:
            issues.append(BindingIssue(
                Diagnostic(f"kernel.binding.{code}", path + field, _key_label(ref.consumer), detail),
                ref.consumer, ref.slot, ref.target, "reference", ordinal,
            ))

        slots = seen.setdefault(ref.consumer, set())
        if ref.slot in slots:
            fail("duplicate_slot", ".slot", "consumer slot already occurs in an earlier reference")
        slots.add(ref.slot)
        contract = coverage.get(ref.consumer)
        if contract is not None and ref.slot not in required[contract].slots:
            fail("extra_slot", ".slot", "slot is not declared by the consumer's required-slot contract")
        if pending is not None and ref.consumer != pending:
            fail("consumer_mismatch", ".consumer", "immediate registration accepts only the pending consumer's references")
        elif ref.consumer != pending and ref.consumer not in declarations:
            fail("unknown_consumer", ".consumer", "consumer is not declared at the requested exact key")

        target = declarations.get(ref.target)
        if target is not None:
            if target.kind != ref.expected_kind:
                fail("kind_mismatch", ".target", f"expected kind {ref.expected_kind}; exact target kind is {target.kind}")
            elif ref.expected_content_pin is not None:
                if target.content_pin is None:
                    fail("content_unavailable", ".expected_content_pin", "target has no content identity for the requested pin")
                elif target.content_pin != ref.expected_content_pin:
                    fail("content_mismatch", ".expected_content_pin", "target content profile or digest differs from the requested pin")
        else:
            candidates = [
                row for row in declarations.values()
                if (row.key.namespace, row.key.local_id) == (ref.target.namespace, ref.target.local_id)
            ]
            expected_kind = [row for row in candidates if row.kind == ref.expected_kind]
            if not candidates:
                fail("missing_reference", ".target", "no declaration has the requested namespace and local ID")
            elif not expected_kind:
                kinds = ", ".join(sorted({row.kind for row in candidates}))
                fail("kind_mismatch", ".target", f"expected kind {ref.expected_kind}; declared kinds: {kinds}")
            else:
                versions = ", ".join(
                    "<unversioned>" if row.key.exact_version is None else row.key.exact_version
                    for row in sorted(expected_kind, key=_version_order)
                )
                fail("version_mismatch", ".target.exact_version", f"no exact version matches; available expected-kind versions: {versions}")
        if len(issues) == issue_begin and target is not None:
            bound.append(BoundReference(ref.consumer, ref.slot, target, ordinal))

    for ordinal, row in enumerate(required):
        path = f"$.required_slots[{ordinal}]"

        def missing(code: str, field: str, detail: str, slot: str = "", slot_ordinal: int | None = None) -> None:
            issues.append(BindingIssue(
                Diagnostic(f"kernel.binding.{code}", path + field, _key_label(row.consumer), detail),
                row.consumer, slot, None, "required_slots", ordinal, slot_ordinal,
            ))

        if pending is not None and row.consumer != pending:
            missing("consumer_mismatch", ".consumer", "immediate registration accepts only the pending consumer's slot contract")
        elif row.consumer != pending and row.consumer not in declarations:
            missing("unknown_consumer", ".consumer", "required-slot consumer is not declared at the requested exact key")
        if coverage[row.consumer] != ordinal:
            missing("duplicate_required_slots", ".consumer", "an earlier required-slot contract already covers this consumer")
            continue
        declared: set[str] = set()
        for slot_ordinal, slot in enumerate(row.slots):
            field = f".slots[{slot_ordinal}]"
            if slot in declared:
                missing("duplicate_slot", field, "slot is repeated in the required-slot contract", slot, slot_ordinal)
                continue
            declared.add(slot)
            if slot not in seen.get(row.consumer, set()):
                missing("missing_slot", field, "required slot has no explicit reference", slot, slot_ordinal)

    return BindingReport(None if issues else FrozenBindings(tuple(bound)), tuple(issues))


def bind_references(
    declarations: FrozenDeclarations,
    references: Iterable[ExplicitReference],
    required_slots: Iterable[RequiredSlots] | None = None,
) -> BindingReport:
    return _analyze_bindings(declarations._lookup, references, required_slots)


def register_bound(
    index: DeclarationIndex,
    record: Declaration,
    references: Iterable[ExplicitReference],
    required_slots: Iterable[RequiredSlots] | None = None,
) -> FrozenBindings:
    """Check duplicates, bind only current targets, append only on full success."""
    previous = index.find(record.key)
    if previous is not None:
        raise _duplicate(record, previous)
    report = _analyze_bindings(index._records, references, required_slots, pending=record.key)
    if not report.valid:
        raise DeclarationError(report.issues[0].diagnostic)
    index.register(record)
    return report.bindings
