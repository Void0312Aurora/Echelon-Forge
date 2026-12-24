"""Independent expected facts for Python and a separately built C++ consumer.

Build tests/composition/native with EF_KERNEL_SOURCE_DIR pointing at native/kernel,
then set EF_COMPOSITION_CONFORMANCE_PROBE to its ef_composition_contract_probe
executable. No root CMake cache, binary autodetection, native extension or runtime
compilation is used by this suite. With no explicit probe the native gate skips;
the Python-to-handwritten-expectation gates still run.

The corpus covers the common text/ordinal representation. Python's broader
declaration text and non-closing snapshot lifecycle have separate Python-only
checks. Native one-way freeze and malformed UTF-8 have separate native checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
from typing import Any

import pytest

from echelon_forge_sdk.composition.declarations import (
    ContentPin,
    Declaration,
    DeclarationError,
    DeclarationIndex,
    DeclarationKey,
)
from echelon_forge_sdk.composition.graph import DependencyEdge, order_dependencies
from echelon_forge_sdk.composition.references import ExplicitReference, RequiredSlots, bind_references, register_bound


Key = tuple[str, str, str | None]
Pin = tuple[str, str] | None
Record = tuple[Key, str, str, int, Pin]
Reference = tuple[Key, str, Key, str, Pin]
Slots = tuple[Key, tuple[str, ...]]
Fact = tuple[str, ...]
Operation = tuple[str, Any]


def _hex(value: str) -> str:
    return value.encode("utf-8").hex() or "_"


def _key(value: Key | None) -> Fact:
    if value is None:
        return "-", "-", "-"
    namespace, local_id, version = value
    return _hex(namespace), _hex(local_id), "-" if version is None else _hex(version)


def _pin(value: Pin) -> Fact:
    return ("-", "-") if value is None else (_hex(value[0]), _hex(value[1]))


def _record(value: Record) -> Fact:
    key, kind, owner, ordinal, pin = value
    return (*_key(key), _hex(kind), _hex(owner), str(ordinal), *_pin(pin))


def _reference(value: Reference) -> Fact:
    consumer, slot, target, kind, pin = value
    return (*_key(consumer), _hex(slot), *_key(target), _hex(kind), *_pin(pin))


def _diagnostic(code: str, path: str, subject: str, detail: str) -> Fact:
    return tuple(_hex(value) for value in (code, path, subject, detail))


def _status(operation: str, diagnostic: Fact | None = None) -> Fact:
    return ("status", operation, "ok") if diagnostic is None else ("status", operation, "error", *diagnostic)


def _records(operation: str, entries: tuple[Record, ...]) -> tuple[Fact, ...]:
    return ((operation, str(len(entries))), *(("record", *_record(row)) for row in entries))


def _found(operation: str, row: Record | None) -> Fact:
    return (operation, "0") if row is None else (operation, "1", *_record(row))


def _bound(consumer: Key, slot: str, ordinal: int, target: Record, tag: str = "bound") -> Fact:
    prefix = (tag, "1") if tag == "binding_find" else (tag,)
    return (*prefix, *_key(consumer), _hex(slot), str(ordinal), *_record(target))


def _issue(
    code: str,
    path: str,
    subject: str,
    detail: str,
    consumer: Key,
    slot: str,
    target: Key | None,
    ordinal: int,
    slot_ordinal: int | None = None,
    source: str = "reference",
) -> Fact:
    return (
        "issue", *_diagnostic(code, path, subject, detail), *_key(consumer), _hex(slot),
        *_key(target), source, str(ordinal), "-" if slot_ordinal is None else str(slot_ordinal),
    )


def _binding(*, bound: tuple[Fact, ...] = (), issues: tuple[Fact, ...] = ()) -> tuple[Fact, ...]:
    assert not (bound and issues), "the expected contract has no partial bindings"
    return (("binding", "0" if issues else "1", "absent" if issues else "present",
             str(len(bound)), str(len(issues))), *bound, *issues)


def _graph_facts(
    order: tuple[str, ...],
    residual: tuple[str, ...] = (),
    issues: tuple[tuple[str, str, str, str], ...] = (),
) -> tuple[Fact, ...]:
    return (
        ("graph", "0" if issues else "1", str(len(order)), str(len(residual)), str(len(issues))),
        *(("order", _hex(node)) for node in order),
        *(("residual", _hex(node)) for node in residual),
        *(("graph_issue", *_diagnostic(*issue)) for issue in issues),
    )


@dataclass(frozen=True)
class Case:
    name: str
    operations: tuple[Operation, ...]
    expected: tuple[Fact, ...]


def _k(local_id: str, version: str | None = None, namespace: str = "assets") -> Key:
    return namespace, local_id, version


def _r(key: Key, kind: str = "texture", ordinal: int = 0, pin: Pin = None, owner: str = "owner/source") -> Record:
    return key, kind, owner, ordinal, pin


def _ref(consumer: Key, slot: str, target: Key, kind: str = "texture", pin: Pin = None) -> Reference:
    return consumer, slot, target, kind, pin


def _label(key: Key) -> str:
    namespace, local_id, version = key
    return f"{namespace}:{local_id}@{'<unversioned>' if version is None else version}"


def _initial(entries: tuple[Record, ...]) -> tuple[Operation, ...]:
    return (*(("register", entry) for entry in entries), ("snapshot", None))


def _initial_facts(entries: tuple[Record, ...]) -> tuple[Fact, ...]:
    # Expected storage is explicitly the input order, not sorted or deduplicated.
    return (*(_status("register") for _ in entries), *_records("snapshot", entries))


C = _k("consumer")
T = _k("target")
CONSUMER = _r(C, "scene", 10)
TARGET = _r(T, ordinal=21, pin=("raw", "digest"))


def _declaration_cases() -> tuple[Case, ...]:
    zebra = _r(_k("zebra"), ordinal=91, pin=("raw", "digest"))
    alpha = _r(_k("alpha", "opaque-version"), "mesh", 4294967295)
    original = _r(_k("item", "1"), ordinal=30, pin=("raw", "a"))
    changed = _r(original[0], "mesh", 500, ("canonical", "b"), "another/source")
    unversioned = _r(_k("item"), "mesh", 10)
    second = _r(_k("item", "2"), "mesh", 20)
    elsewhere = _r(_k("item", "1", "other"), "mesh", 40)
    entries = (CONSUMER, TARGET)
    refs = (_ref(C, "second", T), _ref(C, "first", T))
    cases = [
        Case("registration-order-and-repeat-snapshot", (
            ("register", zebra), ("register", alpha), ("records", None),
            ("find", zebra[0]), ("find", _k("missing")), ("snapshot", None),
            ("snapshot_find", alpha[0]), ("snapshot_find", _k("missing")), ("snapshot", None),
        ), (
            _status("register"), _status("register"), *_records("records", (zebra, alpha)),
            _found("find", zebra), _found("find", None), *_records("snapshot", (zebra, alpha)),
            _found("snapshot_find", alpha), _found("snapshot_find", None),
            *_records("snapshot", (zebra, alpha)),
        )),
        Case("strict-duplicate-key-not-kind-owner-pin-token", (
            ("register", original), ("register", original), ("register", changed),
            ("register", unversioned), ("register", second), ("register", elsewhere),
            ("records", None), ("find", original[0]),
        ), (
            _status("register"),
            _status("register", _diagnostic("kernel.declaration.duplicate", "$.declaration.key", "assets:item@1",
                                           "exact key already declared by owner/source; attempted owner owner/source")),
            _status("register", _diagnostic("kernel.declaration.duplicate", "$.declaration.key", "assets:item@1",
                                           "exact key already declared by owner/source; attempted owner another/source")),
            _status("register"), _status("register"), _status("register"),
            *_records("records", (original, unversioned, second, elsewhere)), _found("find", original),
        )),
        Case("ordered-repeated-targets-and-binding-find", (
            *_initial(entries), ("bind", (refs, ((C, ("first", "second")),))),
            ("binding_find", (C, "first")), ("binding_find", (C, "missing")),
            ("binding_find", (_k("other"), "first")),
        ), (
            *_initial_facts(entries), *_binding(bound=(_bound(C, "second", 0, TARGET), _bound(C, "first", 1, TARGET))),
            _bound(C, "first", 1, TARGET, "binding_find"), ("binding_find", "0"), ("binding_find", "0"),
        )),
        Case("empty-binding-is-present-success", (*_initial(entries), ("bind", ((), None))), (
            *_initial_facts(entries), *_binding(),
        )),
        Case("snapshots-and-bindings-outlive-builder-and-source-snapshot", (
            *_initial(entries), ("bind", ((_ref(C, "slot", T),), None)), ("reset", None),
            ("snapshot_find", T), ("binding_find", (C, "slot")),
            ("register", _r(T, "replacement", 999, ("other", "changed"))), ("snapshot", None),
            ("binding_find", (C, "slot")), ("snapshot_find", C),
        ), (
            *_initial_facts(entries), *_binding(bound=(_bound(C, "slot", 0, TARGET),)), ("reset",),
            _found("snapshot_find", TARGET), _bound(C, "slot", 0, TARGET, "binding_find"),
            _status("register"), *_records("snapshot", (_r(T, "replacement", 999, ("other", "changed")),)),
            _bound(C, "slot", 0, TARGET, "binding_find"), _found("snapshot_find", None),
        )),
    ]

    unicode_entries = tuple(
        _r(_k(name), ordinal=index, owner="opaque owner\0", pin=("", "not-a-digest\0"))
        for index, name in enumerate(("é", "e\u0301", "A/../B", "b", " ", "\ue000", "\U00010000"))
    )
    cases.append(Case("exact-unicode-spellings-and-opaque-pin-fields", (
        *_initial(unicode_entries), *(("snapshot_find", row[0]) for row in unicode_entries),
    ), (
        *_initial_facts(unicode_entries), *(_found("snapshot_find", row) for row in unicode_entries),
    )))

    version_entries = (
        CONSUMER,
        _r(_k("mixed", "1"), "mesh", 11, ("raw", "one")),
        _r(_k("mixed", "2"), ordinal=12, pin=("raw", "two")),
        _r(_k("only-other-kind", "2"), "mesh", 13),
        _r(_k("versioned-only", "1"), ordinal=14),
        _r(_k("unversioned-only"), ordinal=15),
        _r(_k("not-pinned"), ordinal=16),
        _r(_k("pinned"), ordinal=17, pin=("raw", "same")),
        _r(_k("versioned-only", "1", "elsewhere"), ordinal=18),
    )
    # These expected categories, paths and details are literal contract vectors;
    # neither implementation supplies them to the other implementation.
    errors = (
        ("missing-logical", _k("missing"), ("raw", "wanted"), "missing_reference", ".target",
         "no declaration has the requested namespace and local ID"),
        ("missing-namespace", _k("versioned-only", "1", "other"), None, "missing_reference", ".target",
         "no declaration has the requested namespace and local ID"),
        ("exact-kind-before-other-version-and-pin", _k("mixed", "1"), ("raw", "wanted"), "kind_mismatch", ".target",
         "expected kind texture; exact target kind is mesh"),
        ("logical-without-expected-kind", _k("only-other-kind", "1"), None, "kind_mismatch", ".target",
         "expected kind texture; declared kinds: mesh"),
        ("expected-kind-only-other-version", _k("mixed", "3"), ("raw", "wanted"), "version_mismatch", ".target.exact_version",
         "no exact version matches; available expected-kind versions: 2"),
        ("none-is-not-latest", _k("versioned-only"), None, "version_mismatch", ".target.exact_version",
         "no exact version matches; available expected-kind versions: 1"),
        ("version-does-not-fallback-to-none", _k("unversioned-only", "1"), None, "version_mismatch", ".target.exact_version",
         "no exact version matches; available expected-kind versions: <unversioned>"),
        ("content-unavailable", _k("not-pinned"), ("raw", "wanted"), "content_unavailable", ".expected_content_pin",
         "target has no content identity for the requested pin"),
        ("content-profile-mismatch", _k("pinned"), ("other", "same"), "content_mismatch", ".expected_content_pin",
         "target content profile or digest differs from the requested pin"),
        ("content-digest-mismatch", _k("pinned"), ("raw", "other"), "content_mismatch", ".expected_content_pin",
         "target content profile or digest differs from the requested pin"),
    )
    for name, target, pin, code, suffix, detail in errors:
        cases.append(Case(name, (*_initial(version_entries), ("bind", ((_ref(C, "slot", target, pin=pin),), None)),
                                 ("binding_find", (C, "slot"))), (
            *_initial_facts(version_entries), *_binding(issues=(
                _issue(f"kernel.binding.{code}", "$.references[0]" + suffix, _label(C), detail, C, "slot", target, 0),
            )), ("binding_find", "0"),
        )))
    for name, target_record, pin in (
        ("exact-pin-success", version_entries[7], ("raw", "same")),
        ("unpinned-success", version_entries[6], None),
        ("versioned-success", version_entries[2], None),
        ("exact-unversioned-success", version_entries[5], None),
    ):
        cases.append(Case(name, (*_initial(version_entries), ("bind", ((_ref(C, "slot", target_record[0], pin=pin),), None))), (
            *_initial_facts(version_entries), *_binding(bound=(_bound(C, "slot", 0, target_record),)),
        )))

    version_order = (CONSUMER, _r(_k("v", "\U00010000")), _r(_k("v", "\ue000")), _r(_k("v")), _r(_k("v", "a")))
    kinds = (CONSUMER, _r(_k("kind", "2"), "\U00010000"), _r(_k("kind", "1"), "\ue000"))
    cases.extend((
        Case("available-version-none-then-utf8-order", (*_initial(version_order), ("bind", ((_ref(C, "slot", _k("v", "absent")),), None))), (
            *_initial_facts(version_order), *_binding(issues=(
                _issue("kernel.binding.version_mismatch", "$.references[0].target.exact_version", _label(C),
                       "no exact version matches; available expected-kind versions: <unversioned>, a, \ue000, \U00010000",
                       C, "slot", _k("v", "absent"), 0),
            )),
        )),
        Case("available-kinds-use-utf8-order", (*_initial(kinds), ("bind", ((_ref(C, "slot", _k("kind", "absent")),), None))), (
            *_initial_facts(kinds), *_binding(issues=(
                _issue("kernel.binding.kind_mismatch", "$.references[0].target", _label(C),
                       "expected kind texture; declared kinds: \ue000, \U00010000", C, "slot", _k("kind", "absent"), 0),
            )),
        )),
    ))

    other = _r(_k("other"), "scene", 20)
    coverage_entries = (CONSUMER, other, TARGET)
    coverage_refs = (_ref(C, "provided", T), _ref(other[0], "uncovered", T))
    for name, required in (("no-slot-contract", None), ("empty-contract-list", ()), ("only-covered-consumer-constrained", ((C, ("provided",)),))):
        cases.append(Case(name, (*_initial(coverage_entries), ("bind", (coverage_refs, required))), (
            *_initial_facts(coverage_entries), *_binding(bound=(
                _bound(C, "provided", 0, TARGET), _bound(other[0], "uncovered", 1, TARGET),
            )),
        )))
    cases.extend((
        Case("missing-slot-has-required-source-and-slot-ordinal", (*_initial(entries), ("bind", (
            (_ref(C, "provided", T),), ((C, ("provided", "required")),),
        ))), (
            *_initial_facts(entries), *_binding(issues=(
                _issue("kernel.binding.missing_slot", "$.required_slots[0].slots[1]", _label(C),
                       "required slot has no explicit reference", C, "required", None, 0, 1, "required_slots"),
            )),
        )),
        Case("empty-covered-contract-means-extra-slot", (*_initial(entries), ("bind", ((_ref(C, "provided", T),), ((C, ()),)))), (
            *_initial_facts(entries), *_binding(issues=(
                _issue("kernel.binding.extra_slot", "$.references[0].slot", _label(C),
                       "slot is not declared by the consumer's required-slot contract", C, "provided", T, 0),
            )),
        )),
        Case("failed-target-still-occupies-explicit-slot", (*_initial(entries), ("bind", (
            (_ref(C, "present", _k("absent")),), ((C, ("present",)),),
        ))), (
            *_initial_facts(entries), *_binding(issues=(
                _issue("kernel.binding.missing_reference", "$.references[0].target", _label(C),
                       "no declaration has the requested namespace and local ID", C, "present", _k("absent"), 0),
            )),
        )),
        Case("duplicate-extra-missing-source-order", (*_initial(entries), ("bind", (
            (_ref(C, "present", T), _ref(C, "present", T), _ref(C, "extra", T)),
            ((C, ("present", "missing", "present")),),
        ))), (
            *_initial_facts(entries), *_binding(issues=(
                _issue("kernel.binding.duplicate_slot", "$.references[1].slot", _label(C),
                       "consumer slot already occurs in an earlier reference", C, "present", T, 1),
                _issue("kernel.binding.extra_slot", "$.references[2].slot", _label(C),
                       "slot is not declared by the consumer's required-slot contract", C, "extra", T, 2),
                _issue("kernel.binding.missing_slot", "$.required_slots[0].slots[1]", _label(C),
                       "required slot has no explicit reference", C, "missing", None, 0, 1, "required_slots"),
                _issue("kernel.binding.duplicate_slot", "$.required_slots[0].slots[2]", _label(C),
                       "slot is repeated in the required-slot contract", C, "present", None, 0, 2, "required_slots"),
            )),
        )),
        Case("first-required-row-owns-contract", (*_initial(entries), ("bind", ((), ((C, ()), (C, ("ignored",)))))), (
            *_initial_facts(entries), *_binding(issues=(
                _issue("kernel.binding.duplicate_required_slots", "$.required_slots[1].consumer", _label(C),
                       "an earlier required-slot contract already covers this consumer", C, "", None, 1, source="required_slots"),
            )),
        )),
        Case("independent-consumer-target-issues-no-partial", (*_initial(entries), ("bind", (
            (_ref(C, "valid", T), _ref(_k("unknown"), "slot", _k("missing")), _ref(C, "last-valid", T)), None,
        ))), (
            *_initial_facts(entries), *_binding(issues=(
                _issue("kernel.binding.unknown_consumer", "$.references[1].consumer", "assets:unknown@<unversioned>",
                       "consumer is not declared at the requested exact key", _k("unknown"), "slot", _k("missing"), 1),
                _issue("kernel.binding.missing_reference", "$.references[1].target", "assets:unknown@<unversioned>",
                       "no declaration has the requested namespace and local ID", _k("unknown"), "slot", _k("missing"), 1),
            )),
        )),
        Case("unknown-required-consumer-and-its-missing-slot", (*_initial(entries), ("bind", ((), ((_k("unknown"), ("needed",)),)))), (
            *_initial_facts(entries), *_binding(issues=(
                _issue("kernel.binding.unknown_consumer", "$.required_slots[0].consumer", "assets:unknown@<unversioned>",
                       "required-slot consumer is not declared at the requested exact key", _k("unknown"), "", None, 0, source="required_slots"),
                _issue("kernel.binding.missing_slot", "$.required_slots[0].slots[0]", "assets:unknown@<unversioned>",
                       "required slot has no explicit reference", _k("unknown"), "needed", None, 0, 0, "required_slots"),
            )),
        )),
        Case("same-reference-and-required-row-multiple-issue-precedence", (*_initial(entries), ("bind", (
            (_ref(_k("unknown"), "extra", _k("missing")), _ref(_k("unknown"), "extra", T)),
            ((_k("unknown"), ("needed",)), (_k("unknown"), ("ignored",))),
        ))), (
            *_initial_facts(entries), *_binding(issues=(
                _issue("kernel.binding.extra_slot", "$.references[0].slot", "assets:unknown@<unversioned>",
                       "slot is not declared by the consumer's required-slot contract", _k("unknown"), "extra", _k("missing"), 0),
                _issue("kernel.binding.unknown_consumer", "$.references[0].consumer", "assets:unknown@<unversioned>",
                       "consumer is not declared at the requested exact key", _k("unknown"), "extra", _k("missing"), 0),
                _issue("kernel.binding.missing_reference", "$.references[0].target", "assets:unknown@<unversioned>",
                       "no declaration has the requested namespace and local ID", _k("unknown"), "extra", _k("missing"), 0),
                _issue("kernel.binding.duplicate_slot", "$.references[1].slot", "assets:unknown@<unversioned>",
                       "consumer slot already occurs in an earlier reference", _k("unknown"), "extra", T, 1),
                _issue("kernel.binding.extra_slot", "$.references[1].slot", "assets:unknown@<unversioned>",
                       "slot is not declared by the consumer's required-slot contract", _k("unknown"), "extra", T, 1),
                _issue("kernel.binding.unknown_consumer", "$.references[1].consumer", "assets:unknown@<unversioned>",
                       "consumer is not declared at the requested exact key", _k("unknown"), "extra", T, 1),
                _issue("kernel.binding.unknown_consumer", "$.required_slots[0].consumer", "assets:unknown@<unversioned>",
                       "required-slot consumer is not declared at the requested exact key", _k("unknown"), "", None, 0, source="required_slots"),
                _issue("kernel.binding.missing_slot", "$.required_slots[0].slots[0]", "assets:unknown@<unversioned>",
                       "required slot has no explicit reference", _k("unknown"), "needed", None, 0, 0, "required_slots"),
                _issue("kernel.binding.unknown_consumer", "$.required_slots[1].consumer", "assets:unknown@<unversioned>",
                       "required-slot consumer is not declared at the requested exact key", _k("unknown"), "", None, 1, source="required_slots"),
                _issue("kernel.binding.duplicate_required_slots", "$.required_slots[1].consumer", "assets:unknown@<unversioned>",
                       "an earlier required-slot contract already covers this consumer", _k("unknown"), "", None, 1, source="required_slots"),
            )),
        )),
    ))

    immediate_ref = (_ref(C, "input", T),)
    immediate_slots = ((C, ("input",)),)
    cases.append(Case("immediate-atomic-duplicate-before-dangling", (
        ("immediate", (CONSUMER, immediate_ref, immediate_slots)), ("records", None),
        ("register", TARGET), ("immediate", (CONSUMER, immediate_ref, immediate_slots)),
        ("immediate", (CONSUMER, (_ref(C, "input", _k("missing")),), None)),
        ("records", None), ("snapshot", None), ("bind", (immediate_ref, immediate_slots)),
    ), (
        _status("immediate", _diagnostic("kernel.binding.missing_reference", "$.references[0].target", _label(C),
                                         "no declaration has the requested namespace and local ID")),
        *_records("records", ()), _status("register"), _status("immediate"),
        _status("immediate", _diagnostic("kernel.declaration.duplicate", "$.declaration.key", _label(C),
                                         "exact key already declared by owner/source; attempted owner owner/source")),
        *_records("records", (TARGET, CONSUMER)), *_records("snapshot", (TARGET, CONSUMER)),
        *_binding(bound=(_bound(C, "input", 0, TARGET),)),
    )))
    self_record = _r(_k("pending"), ordinal=7)
    pending = self_record[0]
    cases.append(Case("pending-self-foreign-consumers-and-batch-self", (
        ("immediate", (self_record, (_ref(pending, "self", pending),), None)),
        ("register", TARGET),
        ("immediate", (self_record, (_ref(T, "foreign", T),), None)),
        ("immediate", (self_record, (), ((T, ()),))),
        ("records", None), ("register", self_record), ("snapshot", None),
        ("bind", ((_ref(pending, "self", pending),), None)),
    ), (
        _status("immediate", _diagnostic("kernel.binding.missing_reference", "$.references[0].target", _label(pending),
                                         "no declaration has the requested namespace and local ID")),
        _status("register"),
        _status("immediate", _diagnostic("kernel.binding.consumer_mismatch", "$.references[0].consumer", _label(T),
                                         "immediate registration accepts only the pending consumer's references")),
        _status("immediate", _diagnostic("kernel.binding.consumer_mismatch", "$.required_slots[0].consumer", _label(T),
                                         "immediate registration accepts only the pending consumer's slot contract")),
        *_records("records", (TARGET,)), _status("register"), *_records("snapshot", (TARGET, self_record)),
        *_binding(bound=(_bound(pending, "self", 0, self_record),)),
    )))
    cases.append(Case("raw-forward-reference-bind-after-complete-index", (
        ("register", CONSUMER), ("register", TARGET), ("snapshot", None),
        ("bind", (immediate_ref, immediate_slots)),
    ), (
        *_initial_facts(entries), *_binding(bound=(_bound(C, "input", 0, TARGET),)),
    )))
    return tuple(cases)


CYCLE = (
    "kernel.graph.cycle", "$.edges", "",
    "dependency cycle leaves positive-indegree residual nodes; the residual includes downstream blocked nodes",
)


def _graph_case(name: str, nodes: tuple[str, ...], edges: tuple[tuple[str, str], ...], expected: tuple[Fact, ...]) -> Case:
    return Case(name, (("graph", (nodes, edges)),), expected)


GRAPH_CASES = (
    _graph_case("empty-graph", (), (), _graph_facts(())),
    _graph_case("independent-ready-byte-order", ("z", "a", "m"), (), _graph_facts(("a", "m", "z"))),
    _graph_case("prerequisite-first", ("d", "c", "b", "a"), (("a", "c"), ("b", "c"), ("c", "d")),
                _graph_facts(("a", "b", "c", "d"))),
    _graph_case("same-edge-is-inert", ("a", "b", "c"), (("a", "b"), ("a", "b"), ("b", "c")),
                _graph_facts(("a", "b", "c"))),
    _graph_case("node-and-edge-permutation", ("c", "a", "b"), (("b", "c"), ("a", "b"), ("a", "b")),
                _graph_facts(("a", "b", "c"))),
    _graph_case("diamond", ("join", "right", "left", "start"),
                (("start", "right"), ("left", "join"), ("right", "join"), ("start", "left")),
                _graph_facts(("start", "left", "right", "join"))),
    _graph_case("self-cycle", ("a",), (("a", "a"),), _graph_facts((), ("a",), (CYCLE,))),
    _graph_case("cycle-residual-includes-downstream-not-free", ("z", "free", "b", "a"),
                (("a", "b"), ("b", "a"), ("b", "z")), _graph_facts(("free",), ("a", "b", "z"), (CYCLE,))),
    _graph_case("duplicate-node-rejects-with-source-ordinal", ("z", "a", "z"), (), _graph_facts(("a", "z"), issues=(
        ("kernel.graph.duplicate_node", "$.nodes[2]", "z", "node is already declared"),
    ))),
    _graph_case("unknown-endpoint-order-and-duplicate-edge-suppression", ("b", "a"),
                (("x", "a"), ("x", "a"), ("a", "y"), ("x", "y")), _graph_facts(("a", "b"), issues=(
        ("kernel.graph.unknown_endpoint", "$.edges[0].prerequisite", "x", "prerequisite is not a declared node"),
        ("kernel.graph.unknown_endpoint", "$.edges[2].dependent", "y", "dependent is not a declared node"),
        ("kernel.graph.unknown_endpoint", "$.edges[3].prerequisite", "x", "prerequisite is not a declared node"),
        ("kernel.graph.unknown_endpoint", "$.edges[3].dependent", "y", "dependent is not a declared node"),
    ))),
    _graph_case("node-errors-before-endpoint-errors-before-cycle", ("a", "a", "b"),
                (("a", "b"), ("b", "a"), ("absent", "a")), _graph_facts((), ("a", "b"), (
        ("kernel.graph.duplicate_node", "$.nodes[1]", "a", "node is already declared"),
        ("kernel.graph.unknown_endpoint", "$.edges[2].prerequisite", "absent", "prerequisite is not a declared node"), CYCLE,
    ))),
    _graph_case("utf8-not-utf16-order-no-normalization", ("\U00010000", "\ue000", "é", "e\u0301", "a", "A"), (),
                _graph_facts(("A", "a", "e\u0301", "é", "\ue000", "\U00010000"))),
    _graph_case("graph-empty-and-nul-ingress-rejection", ("", "a\0b", "ok"), (), _graph_facts(("ok",), issues=(
        ("kernel.graph.invalid_node", "$.nodes[0]", "", "node must be nonempty UTF-8 without NUL"),
        ("kernel.graph.invalid_node", "$.nodes[1]", "a\0b", "node must be nonempty UTF-8 without NUL"),
    ))),
)

DECLARATION_CASES = _declaration_cases()


def _requests(refs: tuple[Reference, ...], slots: tuple[Slots, ...] | None) -> tuple[str, ...]:
    tokens = [str(len(refs)), "-" if slots is None else str(len(slots))]
    for ref in refs:
        tokens.extend(_reference(ref))
    if slots is not None:
        for consumer, names in slots:
            tokens.extend((*_key(consumer), str(len(names)), *(_hex(name) for name in names)))
    return tuple(tokens)


def _commands(operations: tuple[Operation, ...]) -> str:
    lines = []
    for operation, argument in operations:
        fields: Fact = ()
        if operation == "register":
            fields = _record(argument)
        elif operation in {"find", "snapshot_find"}:
            fields = _key(argument)
        elif operation == "immediate":
            record, refs, slots = argument
            fields = (*_record(record), *_requests(refs, slots))
        elif operation == "bind":
            fields = _requests(*argument)
        elif operation == "binding_find":
            consumer, slot = argument
            fields = (*_key(consumer), _hex(slot))
        elif operation == "graph":
            nodes, edges = argument
            fields = (str(len(nodes)), str(len(edges)), *(_hex(node) for node in nodes),
                      *(_hex(node) for edge in edges for node in edge))
        else:
            assert operation in {"snapshot", "records", "reset"}, operation
        lines.append(" ".join((operation, *fields)))
    return "\n".join(lines) + "\n"


def _py_key(value: Key) -> DeclarationKey:
    return DeclarationKey(*value)


def _py_record(value: Record) -> Declaration:
    key, kind, owner, ordinal, pin = value
    return Declaration(_py_key(key), kind, owner, ordinal, None if pin is None else ContentPin(*pin))


def _plain_key(value: DeclarationKey) -> Key:
    return value.namespace, value.local_id, value.exact_version


def _plain_record(value: Declaration) -> Record:
    pin = value.content_pin
    return (_plain_key(value.key), value.kind, value.owner_ref, value.payload_index,
            None if pin is None else (pin.profile, pin.digest))


def _py_requests(refs: tuple[Reference, ...], slots: tuple[Slots, ...] | None) -> tuple[Any, Any]:
    references = tuple(
        ExplicitReference(_py_key(consumer), slot, _py_key(target), kind, None if pin is None else ContentPin(*pin))
        for consumer, slot, target, kind, pin in refs
    )
    required = None if slots is None else tuple(RequiredSlots(_py_key(consumer), names) for consumer, names in slots)
    return references, required


def _python_facts(operations: tuple[Operation, ...]) -> tuple[Fact, ...]:
    index = DeclarationIndex()
    snapshot = None
    binding = None
    facts: list[Fact] = []
    for operation, argument in operations:
        if operation == "reset":
            index = DeclarationIndex()
            facts.append(("reset",))
        elif operation in {"register", "immediate"}:
            try:
                if operation == "register":
                    index.register(_py_record(argument))
                else:
                    record, refs, slots = argument
                    register_bound(index, _py_record(record), *_py_requests(refs, slots))
            except DeclarationError as error:
                diagnostic = error.diagnostic
                facts.append(_status(operation, _diagnostic(diagnostic.code, diagnostic.path, diagnostic.subject, diagnostic.detail)))
            else:
                facts.append(_status(operation))
        elif operation == "records":
            facts.extend(_records(operation, tuple(_plain_record(row) for row in index.records)))
        elif operation == "snapshot":
            snapshot = index.snapshot()
            facts.extend(_records(operation, tuple(_plain_record(row) for row in snapshot.records)))
        elif operation in {"find", "snapshot_find"}:
            source = index if operation == "find" else snapshot
            assert source is not None
            row = source.find(_py_key(argument))
            facts.append(_found(operation, None if row is None else _plain_record(row)))
        elif operation == "bind":
            assert snapshot is not None
            binding = bind_references(snapshot, *_py_requests(*argument))
            bound = () if binding.bindings is None else tuple(
                _bound(_plain_key(row.consumer), row.slot, row.source_ordinal, _plain_record(row.target))
                for row in binding.bindings.references
            )
            issues = tuple(
                _issue(row.diagnostic.code, row.diagnostic.path, row.diagnostic.subject, row.diagnostic.detail,
                       _plain_key(row.consumer), row.slot, None if row.target is None else _plain_key(row.target),
                       row.source_ordinal, row.slot_ordinal, row.source)
                for row in binding.issues
            )
            # Observe presence and validity directly, rather than deriving them
            # from expected issue count with the expectation-formatting helper.
            facts.append(("binding", "1" if binding.valid else "0", "absent" if binding.bindings is None else "present",
                          str(len(bound)), str(len(issues))))
            facts.extend(bound)
            facts.extend(issues)
        elif operation == "binding_find":
            assert binding is not None
            consumer, slot = argument
            row = None if binding.bindings is None else binding.bindings.find(_py_key(consumer), slot)
            facts.append(("binding_find", "0") if row is None else
                         _bound(_plain_key(row.consumer), row.slot, row.source_ordinal, _plain_record(row.target), "binding_find"))
        elif operation == "graph":
            nodes, edges = argument
            result = order_dependencies(nodes, tuple(DependencyEdge(*edge) for edge in edges))
            facts.append(("graph", "1" if result.valid else "0", str(len(result.order)), str(len(result.residual)), str(len(result.issues))))
            facts.extend(("order", _hex(node)) for node in result.order)
            facts.extend(("residual", _hex(node)) for node in result.residual)
            facts.extend(("graph_issue", *_diagnostic(issue.code, issue.path, issue.subject, issue.detail)) for issue in result.issues)
        else:
            raise AssertionError(operation)
    return tuple(facts)


@pytest.fixture(scope="module")
def native_probe() -> Path:
    configured = os.environ.get("EF_COMPOSITION_CONFORMANCE_PROBE")
    if not configured:
        pytest.skip("native conformance not executed: set EF_COMPOSITION_CONFORMANCE_PROBE to the separately built source consumer")
    probe = Path(configured)
    assert probe.is_file(), f"explicit EF_COMPOSITION_CONFORMANCE_PROBE is not a file: {probe}"
    return probe.resolve()


def _native_facts(probe: Path, commands: str) -> tuple[Fact, ...]:
    result = subprocess.run([str(probe)], input=commands, text=True, encoding="ascii", capture_output=True,
                            cwd=probe.parent, timeout=20, check=False)
    assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
    assert not result.stderr, result.stderr
    return tuple(tuple(line.split()) for line in result.stdout.splitlines())


@pytest.mark.parametrize("case", DECLARATION_CASES, ids=lambda case: case.name)
def test_python_declarations_against_independent_expected_facts(case: Case) -> None:
    assert _python_facts(case.operations) == case.expected


@pytest.mark.parametrize("case", GRAPH_CASES, ids=lambda case: case.name)
def test_python_graph_against_independent_expected_facts(case: Case) -> None:
    assert _python_facts(case.operations) == case.expected


def test_native_and_python_each_match_independent_whole_fact_corpus(native_probe: Path) -> None:
    for case in (*DECLARATION_CASES, *GRAPH_CASES):
        python = _python_facts(case.operations)
        native = _native_facts(native_probe, _commands(case.operations))
        assert python == case.expected, (case.name, "Python versus handwritten expected")
        assert native == case.expected, (case.name, "native versus handwritten expected", native, case.expected)
        assert native == python, (case.name, "whole facts across languages")


def test_python_snapshot_stays_detached_and_registration_remains_open() -> None:
    # This is intentionally not equal to native freeze's one-way closure.
    index = DeclarationIndex()
    index.register(_py_record(CONSUMER))
    old = index.snapshot()
    index.register(_py_record(TARGET))
    assert tuple(_plain_record(row) for row in old.records) == (CONSUMER,)
    assert old.find(_py_key(T)) is None
    assert tuple(_plain_record(row) for row in index.snapshot().records) == (CONSUMER, TARGET)


@pytest.mark.parametrize("text", ("", "x\0y", "\ud800", "\udfff"), ids=("empty", "nul", "high-surrogate", "low-surrogate"))
def test_python_declaration_owner_text_is_not_narrowed_to_native_names(text: str) -> None:
    index = DeclarationIndex()
    key = DeclarationKey(text, text, text)
    record = Declaration(key, text, text, 0, ContentPin(text, text))
    index.register(record)
    assert index.snapshot().find(key) == record


def test_native_only_freeze_closure_and_invalid_utf8_ingress(native_probe: Path) -> None:
    operations = (("register", CONSUMER), ("snapshot", None), ("register", TARGET), ("records", None))
    expected = (
        _status("register"), *_records("snapshot", (CONSUMER,)),
        _status("register", _diagnostic("kernel.declaration.frozen", "", _label(T), "declaration index is frozen")),
        *_records("records", (CONSUMER,)),
    )
    assert _native_facts(native_probe, _commands(operations)) == expected
    # Invalid UTF-8 octets do not have a Python str counterpart. The protocol
    # accepts octets so this native-specific ingress check remains explicit.
    for invalid in ("80", "c0af", "eda080", "f4908080", "e282"):
        commands = "register " + " ".join((invalid, _hex("item"), "-", _hex("texture"), _hex("owner"), "0", "-", "-")) + "\nrecords\n"
        # Subject is an arbitrary native byte string too, so compare its wire
        # octets directly instead of decoding malformed text into Python.
        subject_hex = invalid + b":item@<unversioned>".hex()
        expected = (
            ("status", "register", "error", _hex("kernel.declaration.invalid_key"), _hex("$.declaration.key.namespace_name"),
             subject_hex, _hex("namespace must be nonempty UTF-8 without NUL")),
            ("records", "0"),
        )
        assert _native_facts(native_probe, commands) == expected
