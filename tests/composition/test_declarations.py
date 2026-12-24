from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from echelon_forge_sdk.composition.declarations import (
    ContentPin,
    Declaration,
    DeclarationError,
    DeclarationIndex,
    DeclarationKey,
    DeclarationUnionConflict,
    FrozenDeclarations,
    union_owned_declarations,
)
from echelon_forge_sdk.composition.references import ExplicitReference, RequiredSlots, bind_references, register_bound
from echelon_forge_sdk.composition.values import strict_json_equal


def key(name: str, version: str | None = None, namespace: str = "assets") -> DeclarationKey:
    return DeclarationKey(namespace, name, version)


def record(name: str, *, kind: str = "texture", version: str | None = None, token: int = 0, pin: ContentPin | None = None) -> Declaration:
    return Declaration(key(name, version), kind, "owner/source", token, pin)


def test_exact_keys_not_kind_owner_pin_or_payload_define_duplicates() -> None:
    index = DeclarationIndex()
    first = record("item", version="1", token=8, pin=ContentPin("raw", "digest"))
    index.register(first)
    for duplicate in (first, Declaration(first.key, "mesh", "other", 99, ContentPin("other", "changed"))):
        with pytest.raises(DeclarationError) as raised:
            index.register(duplicate)
        assert raised.value.diagnostic.code == "kernel.declaration.duplicate"
        assert raised.value.diagnostic.path == "$.declaration.key"
        assert index.records == (first,)
    index.register(record("item", version="2"))
    index.register(record("item"))
    assert [row.key.exact_version for row in index.records] == ["1", "2", None]
    assert index.find(key("item", "1")) is first
    assert index.find(key("item", "missing")) is None


def test_owned_union_preserves_order_provenance_and_uses_owner_equivalence() -> None:
    a, b, c = record("a", token=0), record("b", token=1), record("a", token=2)
    later = record("c", token=3)
    sources = (FrozenDeclarations((b, a)), FrozenDeclarations((c, later)))
    payloads = ("same", "other", "same", "third")
    calls = []

    def equivalent(left: int, right: int) -> bool:
        calls.append((left, right))
        return strict_json_equal(payloads[left], payloads[right])

    groups = union_owned_declarations(sources, payloads_equivalent=equivalent)
    assert groups == ((b,), (a, c), (later,))
    assert calls == [(0, 2)]
    # Source snapshots remain immutable and duplicate registration remains strict.
    assert sources[0].records == (b, a)
    assert sources[1].records == (c, later)
    with pytest.raises(DeclarationError):
        FrozenDeclarations((a, c))
    with pytest.raises(TypeError):
        union_owned_declarations(((a, c),), payloads_equivalent=equivalent)


@pytest.mark.parametrize("different", ["kind", "owner", "pin", "payload"])
def test_owned_union_rejects_equal_key_but_incompatible_metadata_or_payload(different) -> None:
    first = record("a", token=0, pin=ContentPin("raw", "digest"))
    second = Declaration(
        first.key,
        "mesh" if different == "kind" else first.kind,
        "another" if different == "owner" else first.owner_ref,
        1,
        ContentPin("other", "digest") if different == "pin" else first.content_pin,
    )
    # Equal pins, and Python's equality of False and zero, must not suffice.
    payloads = (False, 0 if different == "payload" else False)
    calls = []

    def equivalent(left: int, right: int) -> bool:
        calls.append((left, right))
        return strict_json_equal(payloads[left], payloads[right])

    sources = (FrozenDeclarations((first,)), FrozenDeclarations((second,)))
    with pytest.raises(DeclarationUnionConflict) as raised:
        union_owned_declarations(sources, payloads_equivalent=equivalent)
    assert raised.value.previous is first
    assert raised.value.attempted is second
    assert raised.value.diagnostic.code == "kernel.declaration.union_conflict"
    assert calls == ([(0, 1)] if different == "payload" else [])
    assert tuple(source.records for source in sources) == ((first,), (second,))


def test_snapshots_are_structural_immutable_and_independent_of_later_registration() -> None:
    index = DeclarationIndex()
    first = record("z", token=10)
    index.register(first)
    snapshot = index.snapshot()
    index.register(record("a", token=11))
    assert snapshot.records == (first,)
    assert snapshot.find(key("a")) is None
    assert index.snapshot().records == (first, record("a", token=11))
    with pytest.raises(FrozenInstanceError):
        first.kind = "changed"
    with pytest.raises(TypeError):
        snapshot._lookup[key("a")] = first
    with pytest.raises(DeclarationError):
        FrozenDeclarations((first, first))


@pytest.mark.parametrize("name", ["", " ", "A/../B", "é", "e\u0301", "a\0b", "\ud800"])
def test_python_names_keep_owner_string_domain_without_native_ingress_restrictions(name) -> None:
    item = Declaration(DeclarationKey(name, name, name), name, "owner\0\ud800", 2**100, ContentPin("", "opaque"))
    index = DeclarationIndex()
    index.register(item)
    assert index.snapshot().find(item.key) is item


def test_metadata_stores_an_ordinal_not_an_arbitrary_owner_payload() -> None:
    for bad in (True, object(), {}, lambda: None, "1"):
        with pytest.raises(TypeError):
            record("target", token=bad)
    with pytest.raises(ValueError):
        record("target", token=-1)
    with pytest.raises(TypeError):
        DeclarationKey("assets", 1)


def test_raw_forward_and_self_bindings_preserve_request_order_and_repeated_targets() -> None:
    index = DeclarationIndex()
    consumer, target = record("consumer", kind="scene", token=30), record("target", token=40)
    index.register(consumer)
    index.register(target)
    refs = [
        ExplicitReference(consumer.key, "second", target.key, "texture"),
        ExplicitReference(consumer.key, "first", target.key, "texture"),
        ExplicitReference(consumer.key, "self", consumer.key, "scene"),
    ]
    slots = [RequiredSlots(consumer.key, ["first", "second", "self"])]
    report = bind_references(index.snapshot(), refs, slots)
    assert report.valid and report.issues == ()
    assert [ref.slot for ref in report.bindings.references] == ["second", "first", "self"]
    assert [ref.target.payload_index for ref in report.bindings.references] == [40, 40, 30]
    assert [ref.source_ordinal for ref in report.bindings.references] == [0, 1, 2]
    refs.clear()
    slots.clear()
    assert report.bindings.find(consumer.key, "first").target == target
    assert report.bindings.find(consumer.key, "absent") is None


def test_immediate_registration_is_duplicate_first_current_index_and_atomic() -> None:
    index = DeclarationIndex()
    consumer, target = record("consumer", kind="scene", token=30), record("target", token=40)
    refs = [ExplicitReference(consumer.key, "slot", target.key, "texture")]
    with pytest.raises(DeclarationError) as raised:
        register_bound(index, consumer, refs)
    assert raised.value.diagnostic.code == "kernel.binding.missing_reference"
    assert index.records == ()
    index.register(target)
    bindings = register_bound(index, consumer, refs, [RequiredSlots(consumer.key, ("slot",))])
    assert bindings.references[0].target is target
    assert index.records == (target, consumer)
    with pytest.raises(DeclarationError) as raised:
        register_bound(index, consumer, [ExplicitReference(consumer.key, "slot", key("absent"), "texture")])
    assert raised.value.diagnostic.code == "kernel.declaration.duplicate"
    assert index.records == (target, consumer)


def test_immediate_self_and_foreign_consumers_do_not_publish_pending_record() -> None:
    index = DeclarationIndex()
    pending = record("pending")
    with pytest.raises(DeclarationError) as raised:
        register_bound(index, pending, [ExplicitReference(pending.key, "self", pending.key, "texture")])
    assert raised.value.diagnostic.code == "kernel.binding.missing_reference"
    target = record("target")
    index.register(target)
    with pytest.raises(DeclarationError) as raised:
        register_bound(index, pending, [ExplicitReference(target.key, "foreign", target.key, "texture")])
    assert raised.value.diagnostic.code == "kernel.binding.consumer_mismatch"
    assert index.records == (target,)


@pytest.mark.parametrize(
    ("target", "pin", "expected"),
    [
        (key("missing"), None, "missing_reference"),
        (key("mixed", "1"), ContentPin("raw", "wanted"), "kind_mismatch"),
        (key("other-kind", "1"), None, "kind_mismatch"),
        (key("mixed", "3"), None, "version_mismatch"),
        (key("versioned"), None, "version_mismatch"),
        (key("unversioned", "1"), None, "version_mismatch"),
        (key("no-pin"), ContentPin("raw", "wanted"), "content_unavailable"),
        (key("pin"), ContentPin("other", "same"), "content_mismatch"),
        (key("pin"), ContentPin("raw", "other"), "content_mismatch"),
        (key("pin"), ContentPin("raw", "same"), None),
        (key("no-pin"), None, None),
    ],
)
def test_target_kind_version_and_tagged_pin_precedence(target, pin, expected) -> None:
    consumer = record("consumer", kind="scene")
    rows = (
        consumer, record("mixed", kind="mesh", version="1"), record("mixed", version="2"),
        record("other-kind", kind="mesh", version="2"), record("versioned", version="1"),
        record("unversioned"), record("no-pin"), record("pin", pin=ContentPin("raw", "same")),
    )
    report = bind_references(FrozenDeclarations(rows), [ExplicitReference(consumer.key, "slot", target, "texture", pin)])
    if expected is None:
        assert report.valid and report.bindings.references[0].target.key == target
    else:
        assert not report.valid and report.bindings is None
        assert [issue.diagnostic.code for issue in report.issues] == [f"kernel.binding.{expected}"]


def test_batch_issues_are_request_order_then_required_order_without_partial_success() -> None:
    consumer, target = record("consumer", kind="scene"), record("target")
    report = bind_references(
        FrozenDeclarations((consumer, target)),
        [ExplicitReference(consumer.key, "ok", target.key, "texture"),
         ExplicitReference(consumer.key, "missing-target", key("absent"), "texture"),
         ExplicitReference(key("unknown"), "slot", key("also-absent"), "texture")],
        [RequiredSlots(consumer.key, ("ok", "missing-target", "no-reference"))],
    )
    assert report.bindings is None
    assert [(i.diagnostic.code, i.source, i.source_ordinal, i.slot_ordinal) for i in report.issues] == [
        ("kernel.binding.missing_reference", "reference", 1, None),
        ("kernel.binding.unknown_consumer", "reference", 2, None),
        ("kernel.binding.missing_reference", "reference", 2, None),
        ("kernel.binding.missing_slot", "required_slots", 0, 2),
    ]
    assert report.issues[-1].diagnostic.path == "$.required_slots[0].slots[2]"


def test_required_slots_cover_only_explicit_consumers_and_keep_first_contract() -> None:
    consumer, target = record("consumer"), record("target")
    snapshot = FrozenDeclarations((consumer, target))
    ref = ExplicitReference(consumer.key, "provided", target.key, "texture")
    assert bind_references(snapshot, [ref]).valid
    assert bind_references(snapshot, [ref], []).valid
    assert bind_references(snapshot, [ref], [RequiredSlots(target.key, ())]).valid
    extra = bind_references(snapshot, [ref], [RequiredSlots(consumer.key, ())])
    assert [i.diagnostic.code for i in extra.issues] == ["kernel.binding.extra_slot"]
    duplicate = bind_references(snapshot, [ref, ref], [RequiredSlots(consumer.key, ("provided", "missing", "missing")), RequiredSlots(consumer.key, ("other",))])
    assert [i.diagnostic.code for i in duplicate.issues] == [
        "kernel.binding.duplicate_slot", "kernel.binding.missing_slot", "kernel.binding.duplicate_slot", "kernel.binding.duplicate_required_slots",
    ]


@pytest.mark.parametrize("right,coalesces", [
    ({"items": [True, 1, 1.0], "label": "sample"}, True),
    ({"label": "sample", "items": [1, 1, 1.0]}, False),
    ({"label": "sample", "items": [True, 1.0, 1.0]}, False),
    ({"label": "sample", "items": [True, 1.0, 1]}, False),
    ({"label": "sample", "items": [True, 1, 1.0, None]}, False),
])
def test_owned_union_uses_exact_nested_json_comparison(right, coalesces) -> None:
    first, second = record("sample", token=0), record("sample", token=1)
    sources = (FrozenDeclarations((first,)), FrozenDeclarations((second,)))
    payloads = ({"label": "sample", "items": [True, 1, 1.0]}, right)

    def equivalent(left: int, right: int) -> bool:
        return strict_json_equal(payloads[left], payloads[right])

    if coalesces:
        assert union_owned_declarations(sources, payloads_equivalent=equivalent) == ((first, second),)
    else:
        with pytest.raises(DeclarationUnionConflict):
            union_owned_declarations(sources, payloads_equivalent=equivalent)
