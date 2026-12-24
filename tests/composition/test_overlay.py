from __future__ import annotations

from collections import UserDict
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from types import MappingProxyType

import pytest

from echelon_forge_sdk.composition.overlay import merge_contract_spec, merge_json_mapping
from python.experiment.composition import compose_config


@pytest.mark.parametrize("merge", [merge_json_mapping, merge_contract_spec, compose_config])
def test_ordered_recursion_replaces_lists_scalars_null_and_keeps_literal_types(merge) -> None:
    base = {"first": 1, "nested": {"x": True, "y": [1, 2]}, "last": {"x": 1}}
    patch = {"new_b": 2, "nested": {"z": 1.0, "x": 1, "y": [9]}, "last": None, "new_a": 3}
    result = merge(base, patch)
    assert list(result) == ["first", "nested", "last", "new_b", "new_a"]
    assert list(result["nested"]) == ["x", "y", "z"]
    assert result == {"first": 1, "nested": {"x": 1, "y": [9], "z": 1.0}, "last": None, "new_b": 2, "new_a": 3}
    assert type(result["nested"]["x"]) is int
    assert type(result["nested"]["z"]) is float
    result["nested"]["y"].append(7)
    assert base["nested"]["y"] == [1, 2] and patch["nested"]["y"] == [9]


def test_experiment_mapping_json_profile_is_unchecked_and_keeps_opaque_identity() -> None:
    opaque = object()
    base = MappingProxyType({"map": UserDict({"old": (True, 1, 1.0)}), 3: opaque})
    patch = UserDict({"map": MappingProxyType({"new": (None,)}), "float": float("inf")})
    result = compose_config(base, patch)
    assert result["map"] == {"old": [True, 1, 1.0], "new": [None]}
    assert type(result) is type(result["map"]) is dict
    assert result[3] is opaque
    assert result["float"] == float("inf")
    assert list(result) == ["map", 3, "float"]


@pytest.mark.parametrize("base,patch,error", [(None, {}, "base must be a mapping, got NoneType"), ({}, [], "delta must be a mapping, got list")])
def test_experiment_root_admission_remains_with_its_adapter(base, patch, error) -> None:
    with pytest.raises(TypeError) as raised:
        compose_config(base, patch)
    assert str(raised.value) == error


def test_contract_dict_only_recursion_does_not_generalize_to_mapping_or_thaw_tuples() -> None:
    assert merge_contract_spec({"old": 1}, UserDict({"new": (1, 2)})) == UserDict({"new": (1, 2)})
    result = merge_contract_spec(UserDict({"old": 1}), {"new": (1, 2)})
    assert result == {"new": (1, 2)} and type(result) is dict
    with pytest.raises(TypeError):
        merge_contract_spec({}, MappingProxyType({"x": 1}))
    assert merge_json_mapping({"tuple": (1, 2)}, {}) == {"tuple": [1, 2]}
    assert merge_contract_spec({"tuple": (1, 2)}, {}) == {"tuple": (1, 2)}


def test_contract_copy_memos_are_per_value_and_overlap_recopies_values() -> None:
    shared: list[int] = []
    nested = {"a": shared, "b": shared}
    untouched = merge_contract_spec({"x": nested}, {})
    assert untouched["x"]["a"] is untouched["x"]["b"]
    overlapped = merge_contract_spec({"x": nested}, {"x": {}})
    assert overlapped["x"]["a"] is not overlapped["x"]["b"]
    siblings = merge_contract_spec({"a": shared, "b": shared}, {})
    assert siblings["a"] is not siblings["b"]
    replacement = merge_contract_spec(1, nested)
    assert replacement["a"] is replacement["b"] and replacement["a"] is not shared
    patch_siblings = merge_contract_spec({}, {"a": shared, "b": shared})
    assert patch_siblings["a"] is not patch_siblings["b"]


def test_contract_preserves_deepcopy_calls_even_for_overwritten_base_values() -> None:
    events = []

    class Leaf:
        def __init__(self, name):
            self.name = name

        def __deepcopy__(self, memo):
            events.append(self.name)
            return Leaf(self.name + "'")

    result = merge_contract_spec({"gone": Leaf("old"), "nested": {"value": Leaf("kept")}}, {"gone": None, "nested": {}})
    assert events == ["old", "kept", "kept'"]
    assert result["gone"] is None and result["nested"]["value"].name == "kept''"


def test_contract_dispatches_on_the_already_copied_base_value() -> None:
    events = []

    class BecomesDict:
        def __deepcopy__(self, memo):
            events.append("copy-base")
            return {"base": True}

    result = merge_contract_spec({"branch": BecomesDict()}, {"branch": {"patch": 1}})
    assert events == ["copy-base"]
    assert result == {"branch": {"base": True, "patch": 1}}


def test_contract_all_base_copy_effects_happen_before_patch_items_are_read() -> None:
    patch = {"original": True}

    class AddPatchKey:
        def __deepcopy__(self, memo):
            patch["added-during-copy"] = 1.0
            return "copied"

    result = merge_contract_spec({"base": AddPatchKey()}, patch)
    assert list(result) == ["base", "original", "added-during-copy"]
    assert result == {"base": "copied", "original": True, "added-during-copy": 1.0}


def test_contract_dict_subclass_hooks_run_for_replacement_not_recursive_roots() -> None:
    events = []

    class SpecialDict(dict):
        def __deepcopy__(self, memo):
            events.append("hook")
            return {"copied": deepcopy(dict(self), memo)}

    result = merge_contract_spec(SpecialDict(old=1), SpecialDict(new=2))
    assert type(result) is dict and result == {"old": 1, "new": 2} and events == []
    replacement = merge_contract_spec(None, SpecialDict(new=2))
    assert replacement == {"copied": {"new": 2}} and events == ["hook"]


def test_contract_whole_replacement_supports_deepcopy_cycles() -> None:
    cyclic = []
    cyclic.append(cyclic)
    result = merge_contract_spec({"branch": [1]}, {"branch": cyclic})
    assert result["branch"] is result["branch"][0] and result["branch"] is not cyclic
    dictionary = {}
    dictionary["self"] = dictionary
    result = merge_contract_spec(None, dictionary)
    assert result is result["self"] and result is not dictionary
    result = merge_contract_spec(dictionary, {})
    assert result is not result["self"]
    assert result["self"]["self"] is result["self"]


def test_contract_recursive_roots_keep_keys_but_nested_value_copy_observes_key_hooks() -> None:
    class Key:
        def __hash__(self):
            return 1

        def __eq__(self, other):
            return isinstance(other, Key)

        def __deepcopy__(self, memo):
            raise LookupError("nested key copied")

    base_key, patch_key = Key(), Key()
    result = merge_contract_spec({base_key: 1}, {patch_key: 2})
    assert next(iter(result)) is base_key and result[base_key] == 2
    with pytest.raises(LookupError, match="nested key copied"):
        merge_contract_spec({"nested": {base_key: 1}}, {})


def test_copy_failures_and_side_effects_remain_observable() -> None:
    class Fail:
        def __deepcopy__(self, memo):
            raise LookupError("copy failed before replacement")

    with pytest.raises(LookupError, match="copy failed before replacement"):
        merge_contract_spec({"replace": Fail()}, {"replace": None})
    # JSON-container copy never asks an opaque leaf to deepcopy itself.
    opaque = Fail()
    assert merge_json_mapping({"value": opaque}, {})["value"] is opaque


def test_shared_overlays_import_without_runtime_or_optional_packages(tmp_path) -> None:
    root = Path(__file__).resolve().parents[2]
    code = """
import importlib.abc,sys
sys.path.insert(0,sys.argv[1])
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'ef_py','numpy','gymnasium','torch','jsonschema','tools'} or fullname.startswith(('python.rl','python.runtime_bootstrap')):
            raise AssertionError('unexpected import:'+fullname)
sys.meta_path.insert(0,Block())
from echelon_forge_sdk.composition.overlay import merge_json_mapping,merge_contract_spec
from python.experiment.composition import compose_config
assert compose_config({'a':{'x':1}}, {'a':{'y':2}})=={'a':{'x':1,'y':2}}
assert merge_contract_spec({'v':[1]}, {'v':[2]})=={'v':[2]}
"""
    result = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", code, str(root)], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
