"""Owner module identity metadata only; no runtime materialization."""
from dataclasses import replace

import pytest

from python.content.platform_blueprint import ModuleRecord, PlatformAssemblyError, _index_modules_by_ref


def _module(module_id="sample", version="1"):
    return ModuleRecord(module_id, "display", version=version, evidence_refs=("fixture",))


def test_module_reference_coalesces_equal_records_selects_last_and_retains_order():
    first = _module()
    latest = replace(first)
    other = _module("other")
    second_version = _module(version="2")
    indexed = _index_modules_by_ref({"first": first, "other": other, "alias": latest, "version": second_version}, include_conflicting_ref=True)
    assert list(indexed) == ["sample@1", "other@1", "sample@2"]
    assert indexed["sample@1"] is latest
    assert indexed["other@1"] is other
    assert indexed["sample@2"] is second_version


@pytest.mark.parametrize("case,ref", [("different-value", "sample@1"), ("literal-delimiter", "a@b@c")])
def test_module_reference_conflict_preserves_existing_serialized_key(case, ref):
    if case == "different-value":
        first = _module()
        second = replace(first, evidence_refs=("different",))
    else:
        first, second = _module("a@b", "c"), _module("a", "b@c")
    with pytest.raises(PlatformAssemblyError) as error:
        _index_modules_by_ref({"left": first, "right": second}, include_conflicting_ref=True)
    assert str(error.value) == f"platform.native_module_reference_ambiguous:{ref}"


@pytest.mark.parametrize("include_ref", [False, True])
def test_module_reference_index_keeps_both_owner_conflict_spellings(include_ref):
    first = _module()
    second = replace(first, evidence_refs=("different",))
    with pytest.raises(PlatformAssemblyError) as error:
        _index_modules_by_ref({"a": first, "b": second}, include_conflicting_ref=include_ref)
    expected = "platform.native_module_reference_ambiguous"
    assert str(error.value) == (expected + ":sample@1" if include_ref else expected)
