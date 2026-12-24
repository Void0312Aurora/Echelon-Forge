from __future__ import annotations

from collections import UserDict
import json
import math
from pathlib import Path
import subprocess
import sys
from types import MappingProxyType

import pytest

from echelon_forge_sdk.composition.values import (
    ensure_json_value,
    freeze_json_mapping,
    freeze_json_value,
    freeze_metadata,
    inspect_field_keys,
    thaw_json_value,
    thaw_metadata,
)


def test_field_key_facts_do_not_coerce_or_admit_object_types() -> None:
    supplied = UserDict({"kept": True, "extra": 1, 3: "key"})
    facts = inspect_field_keys(supplied, ("required", "kept"))
    assert facts.missing == frozenset({"required"})
    assert facts.unexpected == frozenset({"extra", 3})
    assert not facts.exact
    assert inspect_field_keys(MappingProxyType({"kept": None}), {"kept"}).exact


def test_json_snapshot_preserves_scalar_types_strings_and_order() -> None:
    text = "e\u0301\U0001f642\ud800"
    source = UserDict({"tail": (True, 1, 1.0, -0.0, None, text, 2**100), "head": {"x": []}})
    frozen = freeze_json_mapping(source)
    assert isinstance(frozen, MappingProxyType)
    assert list(frozen) == ["tail", "head"]
    assert type(frozen["tail"]) is tuple
    assert [type(item) for item in frozen["tail"]] == [bool, int, float, float, type(None), str, int]
    assert frozen["tail"][5] == text
    assert math.copysign(1.0, frozen["tail"][3]) == -1.0
    restored = thaw_json_value(frozen)
    assert type(restored) is dict and type(restored["tail"]) is list
    assert list(restored) == ["tail", "head"]
    assert restored["tail"][6] == 2**100


@pytest.mark.parametrize("snapshot", [freeze_json_mapping, freeze_metadata])
def test_snapshot_detaches_repeated_container_aliases_but_does_not_memoize(snapshot) -> None:
    shared = {"items": [1, {"enabled": False}]}
    original = {"first": shared, "second": shared}
    frozen = snapshot(original)
    assert frozen["first"] == frozen["second"]
    assert frozen["first"] is not frozen["second"]
    assert frozen["first"]["items"] is not frozen["second"]["items"]
    shared["items"][1]["enabled"] = True
    shared["items"].append(3)
    original["third"] = 9
    assert list(frozen) == ["first", "second"]
    assert frozen["first"]["items"] == (1, {"enabled": False})
    with pytest.raises(TypeError):
        frozen["first"]["new"] = "mutation"


@pytest.mark.parametrize("thaw", [thaw_json_value, thaw_metadata])
def test_thaw_exports_independently_mutable_containers(thaw) -> None:
    frozen = freeze_json_mapping({"nested": {"items": [1, 2]}})
    first, second = thaw(frozen), thaw(frozen)
    first["nested"]["items"].append(3)
    first["nested"]["other"] = 4
    assert second == {"nested": {"items": [1, 2]}}
    assert frozen["nested"]["items"] == (1, 2)


@pytest.mark.parametrize(
    ("value", "error", "message"),
    [
        ({"a": [{"x": float("nan")}]}, ValueError, "non-finite float at a.[0].x: nan"),
        ({"a": float("inf")}, ValueError, "non-finite float at a: inf"),
        ({"a": float("-inf")}, ValueError, "non-finite float at a: -inf"),
        ({"a": {"": 1}}, TypeError, "mapping keys must be non-empty strings at a: ''"),
        ({1: "x"}, TypeError, "mapping keys must be non-empty strings at <root>: 1"),
        ({"a": {1, 2}}, TypeError, "unsupported JSON value type at a: set"),
        ({"a": object()}, TypeError, "unsupported JSON value type at a: object"),
    ],
)
def test_json_admission_retains_error_categories_and_exact_paths(value, error, message) -> None:
    with pytest.raises(error) as raised:
        freeze_json_mapping(value)
    assert str(raised.value) == message


def test_validation_reports_the_first_input_order_error_and_supports_owner_path() -> None:
    with pytest.raises(TypeError) as raised:
        ensure_json_value({"second": object(), "first": float("nan")}, ("owner",))
    assert str(raised.value) == "unsupported JSON value type at owner.second: object"
    with pytest.raises(TypeError, match="expected a mapping, got list"):
        freeze_json_mapping([])


def test_unchecked_json_value_entries_do_not_gain_admission_or_metadata_coercion() -> None:
    opaque, values = object(), {1, 2}
    source = {1: [{"": opaque, "set": values, "nan": float("nan")}], "1": "separate"}
    frozen = freeze_json_value(source)
    assert list(frozen) == [1, "1"]
    assert frozen[1][0][""] is opaque
    assert frozen[1][0]["set"] is values
    assert math.isnan(frozen[1][0]["nan"])
    restored = thaw_json_value(frozen)
    assert type(restored[1]) is list and restored[1] is not source[1]
    assert restored[1][0][""] is opaque and restored[1][0]["set"] is values


def test_metadata_key_coercion_preserves_collision_replacement_and_first_position() -> None:
    source = {1: {"old": []}, "middle": 2, "1": {"last": [3]}, None: 4, "": 5}
    frozen = freeze_metadata(source)
    assert list(frozen) == ["1", "middle", "None", ""]
    assert frozen["1"] == {"last": (3,)}
    assert source[1] == {"old": []}
    assert thaw_metadata(frozen) == {"1": {"last": [3]}, "middle": 2, "None": 4, "": 5}


def test_metadata_preserves_opaque_mutable_leaves_and_never_calls_deepcopy() -> None:
    class Leaf:
        def __init__(self):
            self.items = []

        def __deepcopy__(self, memo):
            raise AssertionError("metadata must retain opaque leaves")

    leaf = Leaf()
    frozen = freeze_metadata({"nested": [leaf], "also": leaf})
    leaf.items.append(1)
    assert frozen["nested"][0] is leaf and frozen["also"] is leaf
    assert thaw_metadata(frozen)["nested"][0] is leaf
    assert frozen["nested"][0].items == [1]


def test_metadata_set_snapshot_and_export_use_the_existing_repr_order() -> None:
    values = {1, "2", (3, 4)}
    frozen = freeze_metadata({"values": values, "already": frozenset({"x"})})
    assert frozen["values"] == frozenset(values)
    assert type(frozen["values"]) is frozenset
    values.add(5)
    assert 5 not in frozen["values"]
    assert thaw_metadata(frozen) == {"values": ["2", [3, 4], 1], "already": ["x"]}


def test_raw_metadata_thaw_keeps_lists_and_mutable_sets_as_leaves() -> None:
    raw_list, raw_set = [{"nested": (1,)}], {1, 2}
    source = {1: raw_list, "set": raw_set, "tuple": ({"x": (2,)},)}
    result = thaw_metadata(source)
    assert result["1"] is raw_list and result["set"] is raw_set
    assert result["tuple"] == [{"x": [2]}]
    assert thaw_json_value(raw_list) == [{"nested": [1]}]
    assert thaw_json_value(raw_list) is not raw_list


@pytest.mark.parametrize("profile", ["json", "metadata"])
def test_deep_finite_thaw_does_not_add_a_generator_frame_per_level(profile) -> None:
    root = Path(__file__).resolve().parents[2]
    script = """
import sys
sys.path.insert(0, sys.argv[1])
from echelon_forge_sdk.composition.values import thaw_json_value, thaw_metadata
sys.setrecursionlimit(1500)
# CPython 3.12+ inlines comprehensions. Retain the older implementations' frame
# cost on both sides of that change, without changing the caller recursion limit.
depth = 900 if sys.version_info >= (3, 12) else 400
profile = sys.argv[2]
value = 'leaf'
for _ in range(depth):
    value = [value] if profile == 'json' else (value,)
result = thaw_json_value(value) if profile == 'json' else thaw_metadata(value)
for _ in range(depth):
    assert type(result) is list
    result = result[0]
assert result == 'leaf'
"""
    result = subprocess.run([sys.executable, "-I", "-B", "-c", script, str(root), profile], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("operation", [ensure_json_value, freeze_json_value, thaw_json_value, freeze_metadata, thaw_metadata])
def test_cycles_keep_existing_recursion_failure_without_a_new_admission_policy(operation) -> None:
    value = {}
    value["self"] = value
    with pytest.raises(RecursionError):
        operation(value)


def test_shared_values_and_experiment_import_without_native_or_training_dependencies() -> None:
    root = Path(__file__).resolve().parents[2]
    script = """
import importlib.abc
import json
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
class NoRuntime(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'ef_py', 'numpy', 'gymnasium', 'torch', 'stable_baselines3', 'jsonschema'} or fullname == 'python.runtime_bootstrap':
            raise AssertionError('unexpected runtime import: ' + fullname)
sys.meta_path.insert(0, NoRuntime())
from echelon_forge_sdk.composition.values import freeze_json_mapping, freeze_metadata, thaw_metadata
from python.experiment.definition import ConfigComposition
from python.tasking_contracts.common.agent_contracts import DecisionBelief
import echelon_forge_sdk.composition.values as values
assert ConfigComposition('base_v1', {'x': [1]}).delta['x'] == (1,)
assert thaw_metadata(freeze_metadata({1: {2, 3}})) == {'1': [2, 3]}
assert values.__file__.startswith(sys.argv[1])
print(json.dumps({'module': values.__file__, 'source_only': True}))
"""
    result = subprocess.run([sys.executable, "-I", "-B", "-c", script, str(root)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["source_only"] is True
