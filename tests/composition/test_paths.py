from __future__ import annotations

import ast
from collections import UserDict
from collections.abc import MutableMapping
import json
from pathlib import Path
import subprocess
import sys
from types import MappingProxyType, ModuleType

import pytest

from echelon_forge_sdk.composition.paths import (
    ExistingPathError,
    lookup_dict_list_path,
    lookup_mapping_path,
    replace_dict_list_path,
    replace_mapping_path,
)
from python.content import platform_blueprint as platform


@pytest.mark.parametrize(
    ("root", "path", "expected"),
    [
        ({"entity": [{"position": [1, 2, 3]}]}, ("entity", 0, "position", 2), 3),
        ([{"x": None}], (0, "x"), None),
        ({"0": False}, ("0",), False),
        ({"a.b": {"[0]": 1.0}}, ("a.b", "[0]"), 1.0),
        ({" e\u0301 ": {"": "literal"}}, (" e\u0301 ", ""), "literal"),
        ({"\x00\ud800": 2**90}, ("\x00\ud800",), 2**90),
    ],
)
def test_dict_list_lookup_preserves_literal_keys_types_and_positions(root, path, expected) -> None:
    result = lookup_dict_list_path(root, path)
    assert result == expected
    assert type(result) is type(expected)


@pytest.mark.parametrize("lookup", [lookup_dict_list_path, lookup_mapping_path])
@pytest.mark.parametrize("root", [None, 3, [], {}, MappingProxyType({"x": []})])
def test_empty_lookup_returns_the_original_root(lookup, root) -> None:
    assert lookup(root, ()) is root


@pytest.mark.parametrize("replace", [replace_dict_list_path, replace_mapping_path])
def test_empty_replacement_rejects_before_mutation(replace) -> None:
    root = {"original": []}
    with pytest.raises(ValueError) as raised:
        replace(root, (), object())
    assert str(raised.value) == "target_path must not be empty"
    assert root == {"original": []}


@pytest.mark.parametrize(
    ("root", "path"),
    [
        ({}, ("missing",)),
        ({"branch": {}}, ("branch", "missing", "leaf")),
        ({"branch": 1}, ("branch", "leaf")),
        ({"branch": (1,)}, ("branch", 0)),
        ({"branch": [1]}, ("branch", -1)),
        ({"branch": [1]}, ("branch", 1)),
        ({"branch": []}, ("branch", 0)),
        ({"branch": {0: 1}}, ("branch", 0)),
        ({"branch": [1]}, ("branch", "0")),
        (UserDict({"branch": 1}), ("branch",)),
        (MappingProxyType({"branch": 1}), ("branch",)),
        ({"branch": MappingProxyType({"leaf": 1})}, ("branch", "leaf")),
        ({"a.b": 1}, ("a", "b")),
    ],
)
@pytest.mark.parametrize("replace", [False, True])
def test_dict_list_rejections_are_existing_only(root, path, replace) -> None:
    before = repr(root)
    with pytest.raises(ExistingPathError) as raised:
        if replace:
            replace_dict_list_path(root, path, object())
        else:
            lookup_dict_list_path(root, path)
    assert isinstance(raised.value, KeyError)
    assert raised.value.args == (path,)
    assert repr(root) == before


def test_mapping_profile_accepts_mapping_snapshots_but_not_sequences() -> None:
    child = {"0": ["original"]}
    root = MappingProxyType({"branch": UserDict(child)})
    assert lookup_mapping_path(root, ("branch", "0")) is child["0"]
    replacement = {"items": []}
    replace_mapping_path(root, ("branch", "0"), replacement)
    assert root["branch"]["0"] is replacement
    with pytest.raises(TypeError):
        replace_mapping_path(root, ("branch",), {})
    for container in (["value"], ("value",), "value"):
        with pytest.raises(ExistingPathError):
            lookup_mapping_path({"branch": container}, ("branch", "0"))
        with pytest.raises(ExistingPathError):
            replace_mapping_path({"branch": container}, ("branch", "0"), "new")


@pytest.mark.parametrize("replace", [replace_dict_list_path, replace_mapping_path])
def test_replacement_preserves_aliases_key_order_and_original_value_identity(replace) -> None:
    shared = {"first": [], "leaf": object(), "last": 1}
    root = {"left": shared, "right": shared}
    replacement = {"opaque": object(), "items": []}
    assert replace(root, ("left", "leaf"), replacement) is None
    assert root["right"]["leaf"] is replacement
    assert list(shared) == ["first", "leaf", "last"]
    replacement["items"].append(7)
    assert root["left"]["leaf"]["items"] == [7]


class _ObservedDict(dict):
    def __init__(self, values, name, events, *, unreadable=()):
        super().__init__(values)
        self.name, self.events, self.unreadable = name, events, unreadable

    def __contains__(self, key):
        self.events.append((self.name, "contains", key))
        return super().__contains__(key)

    def __getitem__(self, key):
        self.events.append((self.name, "get", key))
        if key in self.unreadable:
            raise AssertionError("replacement read the final value")
        return super().__getitem__(key)

    def __setitem__(self, key, value):
        self.events.append((self.name, "set", key))
        super().__setitem__(key, value)


class _ObservedList(list):
    def __init__(self, values, events):
        super().__init__(values)
        self.events = events

    def __len__(self):
        self.events.append(("list", "len"))
        return super().__len__()

    def __getitem__(self, key):
        self.events.append(("list", "get", key))
        return super().__getitem__(key)

    def __setitem__(self, key, value):
        self.events.append(("list", "set", key))
        super().__setitem__(key, value)


@pytest.mark.parametrize("replace", [False, True])
def test_dict_list_access_order_matches_membership_then_get_or_final_set(replace) -> None:
    events = []
    root = _ObservedDict({"branch": _ObservedList([{"leaf": 1}], events)}, "root", events)
    if replace:
        replace_dict_list_path(root, ("branch", 0), 2)
    else:
        assert lookup_dict_list_path(root, ("branch", 0)) == {"leaf": 1}
    assert events == [
        ("root", "contains", "branch"),
        ("root", "get", "branch"),
        ("list", "len"),
        ("list", "set" if replace else "get", 0),
    ]


@pytest.mark.parametrize("replace", [replace_dict_list_path, replace_mapping_path])
def test_final_update_never_reads_the_original_leaf(replace) -> None:
    events = []
    leaf = _ObservedDict({"leaf": 1}, "child", events, unreadable=("leaf",))
    root = _ObservedDict({"branch": leaf}, "root", events)
    replace(root, ("branch", "leaf"), 2)
    assert events == [
        ("root", "contains", "branch"), ("root", "get", "branch"),
        ("child", "contains", "leaf"), ("child", "set", "leaf"),
    ]
    assert dict.__getitem__(leaf, "leaf") == 2


def test_negative_list_component_rejects_without_length_or_getitem() -> None:
    events = []
    root = _ObservedList([1], events)
    with pytest.raises(ExistingPathError):
        replace_dict_list_path(root, (-1,), 2)
    assert events == []


class _ObservedMapping(MutableMapping):
    def __init__(self, values, events):
        self.values, self.events = dict(values), events

    def __contains__(self, key):
        self.events.append(("mapping", "contains", key))
        return key in self.values

    def __getitem__(self, key):
        self.events.append(("mapping", "get", key))
        return self.values[key]

    def __setitem__(self, key, value):
        self.events.append(("mapping", "set", key))
        self.values[key] = value

    def __delitem__(self, key):
        del self.values[key]

    def __iter__(self):
        return iter(self.values)

    def __len__(self):
        return len(self.values)


def test_mapping_profile_preserves_custom_mapping_access_order() -> None:
    events = []
    child = _ObservedMapping({"leaf": 1}, events)
    replace_mapping_path({"branch": child}, ("branch", "leaf"), 2)
    assert events == [("mapping", "contains", "leaf"), ("mapping", "set", "leaf")]
    events.clear()
    assert lookup_mapping_path({"branch": child}, ("branch", "leaf")) == 2
    assert events == [("mapping", "contains", "leaf"), ("mapping", "get", "leaf")]


def _platform_fixture(definition, path, value):
    expected_type = {bool: "boolean", int: "int", float: "float", str: "string"}[type(value)]
    blueprint = platform.PlatformBlueprint(
        "fixture.paths", "1", "aircraft", (), override_types=(("override", expected_type),),
    )
    plan = platform.resolve_platform_assembly(
        assembly_id="fixture.paths.assembly", blueprint=blueprint, selections=(), modules={},
        parameter_overrides={"override": value},
    )
    projection = platform.LegacyUnitProjection(
        plan.blueprint_ref, definition, override_paths=(("override", path),),
    )
    return plan, projection


def test_platform_update_retains_mapping_access_order_without_final_read() -> None:
    events = []
    child = _ObservedDict({"leaf": 1}, "child", events, unreadable=("leaf",))
    document = _ObservedDict({"name": "Fixture", "type": "aircraft", "branch": child}, "root", events)
    plan, projection = _platform_fixture(
        {"name": "Fixture", "type": "aircraft", "branch": {"leaf": 1}}, "branch.leaf", 2,
    )
    assert platform._project_legacy_unit_definition(plan, projection, {}, document, check_only=False) is False
    assert events == [
        ("root", "contains", "branch"), ("root", "get", "branch"),
        ("child", "contains", "leaf"), ("child", "set", "leaf"),
    ]
    assert dict.__getitem__(child, "leaf") == 2


@pytest.mark.parametrize(
    ("existing", "projected", "differs"),
    [(1, 1, False), (1.0, 1, True), (1, 1.0, True), (-0.0, 0.0, True), (True, True, False)],
)
def test_platform_check_only_retains_exact_numeric_serialization(existing, projected, differs) -> None:
    document = {"name": "Fixture", "type": "aircraft", "branch": {"leaf": existing}}
    plan, projection = _platform_fixture(document, "branch.leaf", projected)
    snapshot = projection.definition
    assert platform._project_legacy_unit_definition(plan, projection, {}, snapshot, check_only=True) is differs
    lowered = platform.lower_to_legacy_unit_definition(plan, projection, modules={})
    assert type(lowered["branch"]["leaf"]) is type(projected)
    assert platform.validate_legacy_unit_projection(plan, projection, modules={}) == platform._json_digest(lowered)
    assert type(snapshot["branch"]["leaf"]) is type(existing)
    assert snapshot["branch"]["leaf"] == existing


@pytest.mark.parametrize(("existing", "projected"), [(True, 1), (1, True), (False, 0), (1, 2)])
def test_platform_check_only_keeps_bool_integer_mismatch_and_owner_error(existing, projected) -> None:
    plan, projection = _platform_fixture(
        {"name": "Fixture", "type": "aircraft", "branch": {"leaf": existing}}, "branch.leaf", projected,
    )
    with pytest.raises(platform.PlatformAssemblyError) as raised:
        platform.validate_legacy_unit_projection(plan, projection, modules={})
    assert str(raised.value) == "platform.native_definition_projection_mismatch"


@pytest.mark.parametrize("path", ["branch.0", "branch.missing", "branch.leaf.x", "a.b", "", ".branch"])
def test_platform_dot_grammar_rejects_missing_fields_without_creating_or_accepting_lists(path) -> None:
    original = {"name": "Fixture", "type": "aircraft", "branch": [1], "a.b": 1}
    plan, projection = _platform_fixture(original, path, 2)
    for operation in (platform.lower_to_legacy_unit_definition, platform.validate_legacy_unit_projection):
        with pytest.raises(platform.PlatformAssemblyError) as raised:
            operation(plan, projection, modules={})
        assert str(raised.value) == f"platform.native_field_unknown:{path}"
    assert original == {"name": "Fixture", "type": "aircraft", "branch": [1], "a.b": 1}


def test_container_keyerror_is_not_translated_as_a_mechanical_missing_path() -> None:
    failure = KeyError("container get failure")

    class Broken(_ObservedDict):
        def __getitem__(self, key):
            raise failure

    document = Broken({"name": "Fixture", "type": "aircraft", "branch": {}}, "root", [])
    plan, projection = _platform_fixture(
        {"name": "Fixture", "type": "aircraft", "branch": {"leaf": 1}}, "branch.leaf", 2,
    )
    for check_only in (False, True):
        with pytest.raises(KeyError) as raised:
            platform._project_legacy_unit_definition(plan, projection, {}, document, check_only=check_only)
        assert raised.value is failure


def _load_generation_source_slice(monkeypatch):
    """Execute the source-only generation slice, not the native-backed compiler.

    Only package-relative imports are replaced by the actual clone/request source
    definitions. No ef_py stub is installed; full owner imports/integration still
    belong to the separately selected Scenario regression suite.
    """
    root = Path(__file__).resolve().parents[2]

    def load(relative, name, injected):
        source = root / relative
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        tree.body = [node for node in tree.body if not isinstance(node, ast.ImportFrom) or not node.level]
        module = ModuleType(name)
        module.__dict__.update(injected)
        monkeypatch.setitem(sys.modules, name, module)
        exec(compile(tree, str(source), "exec"), module.__dict__)
        return module

    common_tree = ast.parse((root / "python/scenario/compiler/common.py").read_text(encoding="utf-8"))
    scalar_assignment = next(
        node for node in common_tree.body if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "_SCALAR_TYPES" for target in node.targets)
    )
    scalar_namespace = {}
    exec(compile(ast.Module([scalar_assignment], type_ignores=[]), "<scenario scalar types>", "exec"), scalar_namespace)
    clone = load("python/scenario/compiler/clone.py", "_paths_clone_source_slice", scalar_namespace)
    request = load("python/scenario/compiler/generation_request.py", "_paths_request_source_slice", {
        "_clone_scenario_value": clone._clone_scenario_value,
    })
    generation = load("python/scenario/compiler/generation_runtime.py", "_paths_generation_source_slice", {
        "_clone_scenario_value": clone._clone_scenario_value,
        "ScenarioGenerationRequest": request.ScenarioGenerationRequest,
        "validate_scenario_generation_request": request.validate_scenario_generation_request,
    })
    return generation, request


@pytest.mark.parametrize(
    ("path", "expected"),
    [((" entity ", 0, "position", -1), ("entity", 0, "position", -1)), (("0", 2.5), ("0", "2.5")), ((), ())],
)
def test_scenario_source_grammar_stays_at_its_owner(monkeypatch, path, expected) -> None:
    generation, _ = _load_generation_source_slice(monkeypatch)
    assert generation._normalize_path(path) == expected


@pytest.mark.parametrize(("path", "error", "message"), [
    ((True,), TypeError, "path components must be str or int"),
    ((False,), TypeError, "path components must be str or int"),
    ((" ",), ValueError, "path components must not be blank"),
    ((None,), ValueError, "path components must not be blank"),
])
def test_scenario_source_grammar_rejects_bool_and_blank(monkeypatch, path, error, message) -> None:
    generation, _ = _load_generation_source_slice(monkeypatch)
    with pytest.raises(error) as raised:
        generation.ScenarioGenerationVariationSpec("variation", path, "set", value=2)
    assert str(raised.value) == message


def _generation_request(request):
    return request.ScenarioGenerationRequest(
        request_id="fixture.paths", generation_kind="scenario_variation", source="analyst_authored",
        generator_version="fixture.paths.v1", deterministic_seed=17, baseline_scenario_ref="scenario:paths",
        replay_envelope_ref="replay:paths",
        evidence_refs=(request.ScenarioGenerationEvidenceRef("scenario:paths", "baseline_scenario", "fixture"),),
    )


def test_generation_source_actual_call_keeps_cloning_and_local_container_creation(monkeypatch) -> None:
    generation, request = _load_generation_source_slice(monkeypatch)
    source = {"scenario_name": "Paths", "entities": [{"position": [1, 2, 3]}]}
    replacement = {"nested": [4]}
    spec = generation.ScenarioGenerationVariationSpec("variation", ("entities", 0, "position", 1), "set", value=replacement)
    intervention = generation.ScenarioGenerationInterventionSpec("intervention", "command_variant", payload={"intent": "fixture"})
    artifact = generation.build_scenario_generation_runtime_artifact(
        _generation_request(request), baseline_setup_ref="setup:paths", baseline_scenario_data=source,
        variations=(spec,), interventions=(intervention,),
    )
    assert artifact.applied_variations[0].baseline_value == 2
    assert artifact.generated_scenario_data["entities"][0]["position"] == [1, {"nested": [4]}, 3]
    assert artifact.generated_scenario_data["meta"]["generated_interventions"][0]["intervention_id"] == "intervention"
    replacement["nested"].append(9)
    first = artifact.instantiate_generated_scenario()
    first["entities"][0]["position"][1]["nested"].append(5)
    assert artifact.instantiate_generated_scenario()["entities"][0]["position"][1] == {"nested": [4]}
    assert source == {"scenario_name": "Paths", "entities": [{"position": [1, 2, 3]}]}


@pytest.mark.parametrize(("path", "text"), [(("entities", -1), "entities[-1]"), (("entities", 1), "entities[1]"), (("missing", "leaf"), "missing.leaf")])
def test_generation_source_actual_call_keeps_missing_path_keyerror(monkeypatch, path, text) -> None:
    generation, request = _load_generation_source_slice(monkeypatch)
    spec = generation.ScenarioGenerationVariationSpec("variation", path, "set", value=2)
    with pytest.raises(KeyError) as raised:
        generation.build_scenario_generation_runtime_artifact(
            _generation_request(request), baseline_setup_ref="setup:paths", baseline_scenario_data={"entities": [{}]}, variations=(spec,),
        )
    assert type(raised.value) is KeyError
    assert raised.value.args == (f"path {text!r} does not exist",)


def test_common_paths_and_platform_import_without_native_or_training_dependencies() -> None:
    root = Path(__file__).resolve().parents[2]
    script = """
import importlib.abc
import json
import sys
sys.path.insert(0, sys.argv[1])
class NoRuntime(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'ef_py', 'numpy', 'gymnasium', 'torch', 'stable_baselines3', 'jsonschema', 'tools'} or fullname == 'python.runtime_bootstrap':
            raise AssertionError('unexpected runtime import: ' + fullname)
sys.meta_path.insert(0, NoRuntime())
from echelon_forge_sdk.composition.paths import lookup_dict_list_path, replace_mapping_path
from python.content.platform_blueprint import LegacyUnitProjection
document = {'branch': [{'leaf': 1}]}
assert lookup_dict_list_path(document, ('branch', 0, 'leaf')) == 1
replace_mapping_path(document, ('branch',), [2])
assert document == {'branch': [2]}
assert LegacyUnitProjection('fixture@1', {'name': 'Fixture'}).definition['name'] == 'Fixture'
print(json.dumps({'source_only': True}))
"""
    result = subprocess.run([sys.executable, "-I", "-B", "-c", script, str(root)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"source_only": True}
