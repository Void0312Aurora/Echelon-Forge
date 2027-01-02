"""Recursive offline Environment operations through real World/Scenario owners."""
from dataclasses import replace
import json
from pathlib import Path

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from python.composition.byte_facts import RawFileSnapshot
from python.composition.declarations import ContentPin, Declaration, DeclarationKey
from python.composition.identity import encode_codepoint_finite_json_bytes
from python.scenario.compiler import compile_world_bundle_scenario
from python.scenario.environment_substrate.composition import (
    EnvironmentCompositionNode as Node,
    EnvironmentManifestSource as Source,
    EnvironmentPropertyPatch as Patch,
    compile_environment_composition,
)
from python.scenario.world_resources import WorldResourceInput, compile_world_resources, publish_composed_environment
from tests.scenario.test_world_resource_bundle import _bundle, _definition, _resources


def _source(name, value):
    data = value if isinstance(value, bytes) else encode_codepoint_finite_json_bytes(value)
    snapshot = RawFileSnapshot(Path(name + ".json"), data)
    return Source(Declaration(DeclarationKey("environment.tests", name, "1"), "environment.manifest",
                              "tests.environment", content_pin=ContentPin("raw-file-sha256.v1", snapshot.sha256)), snapshot)


@pytest.fixture
def population():
    return json.loads(_bundle().product("environment_manifest").snapshot.data)


def _split(population):
    left, right = dict(population), dict(population)
    left["objects"], right["objects"] = population["objects"][:1], population["objects"][1:]
    return _source("left", left), _source("right", right)


def _selected_inputs(composition, original=None):
    selected = publish_composed_environment(composition, key=DeclarationKey("environment.tests", "composed", "1"))
    return (*selected, *(item for item in original or _resources()
                         if item.declaration.kind != "environment.generator_request"))


def _compiled_world(composition, previous=None):
    resources = _selected_inputs(composition)
    return compile_world_resources(_definition(resources), resources, previous=previous)


def test_recursive_reference_include_compose_patch_derive_reaches_existing_scenario(population):
    left, right = _split(population)
    selected = Node("left", "reference", (left,))
    included = Node("right", "include", (right,))
    combined = Node("combined", "compose", (selected, included), manifest_id="composed-region")
    item = next(item for item in population["objects"] if item["geometry"]["geometry_type"] == "rect"
                and any(c["family"] == "surface_material" for c in item["components"]))
    x = item["geometry"]["coordinates"]["x"]
    patched = Node("patched", "patch", (combined,), manifest_id="patched-region", patches=(
        Patch(item["object_id"], ("geometry", "x"), encode_codepoint_finite_json_bytes(x), b"100.0", "m"),
    ))
    root = Node("derived", "derive", (patched,), projection_profile_id="terrain-rect-surface-v1",
                product_kinds=("surface_zone_index",))
    result = compile_environment_composition(root)
    assert result.products[0].manifest is left.snapshot
    assert result.products[-1].derived_products is not None
    compiled = compile_world_bundle_scenario(_compiled_world(result))
    assert compiled.zone_count == compiled.entity_count == 1
    assert compiled.instantiate()["environment"]["zones"][0]["x"] == 100.0
    assert json.loads(left.snapshot.data)["objects"][0]["geometry"]["coordinates"]["x"] == x
    again = compile_environment_composition(root, previous=result)
    assert again.build_record.data == result.build_record.data
    assert len(again.reused_nodes) == len(result.products)
    assert all(a is b for a, b in zip(again.products, result.products))


def test_explicit_overlay_replacement_has_no_hidden_precedence(population):
    base = _source("base", population)
    changed = json.loads(base.snapshot.data)
    changed["objects"] = changed["objects"][:1]
    item = changed["objects"][0]
    item["geometry"]["coordinates"]["x"] = 250.0
    overlay = _source("overlay", changed)
    with pytest.raises(ValueError, match="explicit_conflict_targets"):
        compile_environment_composition(Node("bad", "overlay", (base, overlay), manifest_id="bad"))
    plan = Node("overlay", "overlay", (base, overlay), manifest_id="overlaid",
                replace_object_ids=(item["object_id"],))
    result = compile_environment_composition(plan)
    assert len(json.loads(result.manifest.data)["objects"]) == len(population["objects"])
    assert json.loads(result.manifest.data)["objects"][0] == item
    with pytest.raises(ValueError, match="explicit_conflict_targets"):
        compile_environment_composition(replace(plan, replace_object_ids=("missing-object",)))
    with pytest.raises(ValueError, match="object_conflict"):
        compile_environment_composition(Node("bad", "compose", (base, base), manifest_id="bad"))


@pytest.mark.parametrize("change", ["frame", "seed", "profile"])
def test_incompatible_composition_does_not_normalize_away_semantic_difference(population, change):
    left, right = _split(population)
    value = json.loads(right.snapshot.data)
    if change == "frame":
        value["coordinate_frame"] = "ecef"
    elif change == "seed":
        value["generation"]["deterministic_seed"] += 1
    else:
        value["projection_profiles"][0]["surface_code_mapping"]["Concrete"] = "Asphalt"
    with pytest.raises(ValueError, match="incompatible_manifest_semantics"):
        compile_environment_composition(Node("combined", "compose", (left, _source("changed", value)), manifest_id="new"))


@pytest.mark.parametrize("failure", ["unit", "missing", "stale", "overlap", "property", "value"])
def test_patch_rejects_before_publication_and_preserves_sources(population, failure):
    source = _source("original", population)
    item = population["objects"][0]
    patch = Patch(item["object_id"], ("geometry", "x"),
                  encode_codepoint_finite_json_bytes(item["geometry"]["coordinates"]["x"]), b"17.0", "m")
    if failure == "unit":
        patch = replace(patch, unit="km")
    elif failure == "missing":
        patch = replace(patch, object_id="absent")
    elif failure == "stale":
        patch = replace(patch, expected_json=b"9999999")
    elif failure == "property":
        patch = replace(patch, property_path=("provenance", "generator_id"))
    elif failure == "value":
        patch = replace(patch, replacement_json=b"true")
    plan = Node("patched", "patch", (source,), manifest_id="new",
                patches=(patch, patch) if failure == "overlap" else (patch,))
    with pytest.raises(ValueError):
        compile_environment_composition(plan)
    assert json.loads(source.snapshot.data) == population


def test_shared_dag_and_domain_relation_cycle_are_not_build_cycle(population):
    # Relationship semantics remain with the selected domain; the compiler never
    # turns payload adjacency or multi-parent association into expansion edges.
    population["relationships"] = [
        {"type": "adjacency", "source": "a", "target": "b"},
        {"type": "adjacency", "source": "b", "target": "a"},
    ]
    source = _source("source", population)
    leaf = Node("leaf", "reference", (source,))
    first = Node("first", "include", (leaf,))
    second = Node("second", "include", (leaf,))
    root = Node("root", "overlay", (first, second), manifest_id="shared",
                replace_object_ids=tuple(item["object_id"] for item in population["objects"]))
    assert len(compile_environment_composition(root).products) == 4
    # Even maliciously constructed cyclic input is diagnosed without recursion.
    object.__setattr__(leaf, "inputs", (root,))
    with pytest.raises(ValueError, match="build_cycle"):
        compile_environment_composition(root)


def test_only_changed_branch_and_downstream_rebuild(population):
    left, right = _split(population)
    left_node = Node("left", "reference", (left,))
    right_node = Node("right", "include", (right,))
    root = Node("root", "compose", (left_node, right_node), manifest_id="combined")
    first = compile_environment_composition(root)
    changed = json.loads(left.snapshot.data)
    changed["objects"][0]["geometry"]["coordinates"]["x"] += 1.0
    plan = replace(root, inputs=(replace(left_node, inputs=(_source("left", changed),)), right_node))
    incremental = compile_environment_composition(plan, previous=first)
    clean = compile_environment_composition(plan)
    assert incremental.reused_nodes == ("right",)
    assert incremental.build_record.data == clean.build_record.data
    assert incremental.manifest.data == clean.manifest.data


@pytest.mark.parametrize("failure", ["pin", "kind", "version", "contract", "unknown_field", "duplicate_object"])
def test_selected_source_rejects_wrong_identity_or_contract(population, failure):
    source = _source("source", population)
    if failure in {"pin", "kind", "version"}:
        declaration = source.declaration
        if failure == "pin":
            declaration = replace(declaration, content_pin=ContentPin("raw-file-sha256.v1", "0" * 64))
        elif failure == "kind":
            declaration = replace(declaration, kind="world.source_evidence")
        else:
            declaration = replace(declaration, key=replace(declaration.key, exact_version=None))
        with pytest.raises(ValueError):
            Source(declaration, source.snapshot)
        return
    if failure == "contract":
        population["contract_version"] = "unselected"
    elif failure == "unknown_field":
        population["extra_semantics"] = "not admitted"
    else:
        population["objects"].append(population["objects"][0])
    with pytest.raises((ValueError, TypeError)):
        compile_environment_composition(Node("root", "include", (_source("source", population),)))


def test_surface_patch_is_typed_and_held_derivation_is_not_released(population):
    source = _source("source", population)
    item = next(item for item in population["objects"] if any(
        component["family"] == "surface_material" for component in item["components"]))
    component = next(c for c in item["components"] if c["family"] == "surface_material")
    patch = Patch(item["object_id"], ("component", component["component_id"], "surface"),
                  encode_codepoint_finite_json_bytes(component["attributes"]["surface"]), b'"Water"', "surface_code")
    root = Node("patch", "patch", (source,), manifest_id="surface-patched", patches=(patch,))
    result = compile_environment_composition(root)
    compiled = compile_world_bundle_scenario(_compiled_world(result))
    assert compiled.instantiate()["environment"]["zones"][0]["surface"] == "Water"
    with pytest.raises(ValueError, match="held_capability"):
        compile_environment_composition(Node("derived", "derive", (root,),
            projection_profile_id="terrain-rect-surface-v1", product_kinds=("movement_cost_grid",)))


def test_duplicate_plan_identity_and_tampered_incremental_product_are_rejected(population):
    left, right = _split(population)
    root = Node("root", "compose", (Node("input", "include", (left,)), Node("input", "include", (right,))),
                manifest_id="combined")
    with pytest.raises(ValueError, match="duplicate_node_identity"):
        compile_environment_composition(root)
    root = Node("root", "include", (left,))
    previous = compile_environment_composition(root)
    changed = json.loads(left.snapshot.data)
    changed["manifest_id"] = "not-the-retained-publication"
    tampered = replace(previous.products[0], manifest=_source("changed", changed).snapshot)
    with pytest.raises(ValueError, match="previous_product_inventory_mismatch"):
        compile_environment_composition(root, previous=replace(previous, products=(tampered,)))


def test_composed_zone_reaches_real_native_scenario_setup(population):
    from python.simulation.facade_batch import FacadeBatchBackend

    source = _source("source", population)
    result = compile_environment_composition(Node("selected", "include", (source,)))
    compiled = compile_world_bundle_scenario(_compiled_world(result))
    assert compiled.zone_count == 1
    # Native setup is exercised by the existing backend, not a second in-memory
    # zone evaluator. This assertion is not a ground movement/surface query.
    database = str(Path(__file__).resolve().parents[2] / "examples/config/database")
    backend = FacadeBatchBackend(database_path=database, compiled_scenario=compiled)
    try:
        snapshot = backend.reset()
        assert len(snapshot.entity_keys) == 1
    finally:
        backend.close()


def _composed(population, *, leaf_name="west"):
    left, right = _split(population)
    first = Node(leaf_name, "reference", (left,))
    second = Node("east", "include", (right,))
    return compile_environment_composition(Node("joined", "compose", (first, second), manifest_id="region"))


def test_composition_recipe_change_preserves_only_compatible_world_products(population):
    first = _compiled_world(_composed(population))
    revised = _composed(population, leaf_name="renamed")
    incremental = _compiled_world(revised, previous=first)
    assert incremental.manifest.data == _compiled_world(revised).manifest.data != first.manifest.data
    assert first.product("environment_lineage").snapshot.sha256 != incremental.product("environment_lineage").snapshot.sha256
    assert first.product("environment_manifest").snapshot.data == incremental.product("environment_manifest").snapshot.data
    assert first.product("environment_manifest").recipe_pin != incremental.product("environment_manifest").recipe_pin
    for role in ("zone_projection", "derived_products", "prefab:aircraft"):
        assert first.product(role) is incremental.product(role)
    assert "environment_lineage" in dict(incremental.product("environment_manifest").input_pins)


@pytest.mark.parametrize("change", [
    "omitted", "owner", "root", "version", "leaf", "edge", "cycle", "unreachable", "output", "producer", "patch_unit",
])
def test_independently_repinned_invalid_lineage_refused_before_reuse(population, change):
    if change == "patch_unit":
        item = population["objects"][0]
        patch = Patch(item["object_id"], ("geometry", "x"),
                      encode_codepoint_finite_json_bytes(item["geometry"]["coordinates"]["x"]), b"17.0", "m")
        composed = compile_environment_composition(Node(
            "patched", "patch", (_source("source", population),), manifest_id="region", patches=(patch,),
        ))
    else:
        composed = _composed(population)
    previous = _compiled_world(composed)
    primary, proof, *other = _selected_inputs(composed)
    data = json.loads(proof.snapshot.data)
    if change == "omitted":
        with pytest.raises(ValueError, match="composition_lineage_mismatch"):
            _definition((primary, *other))
        return
    if change == "owner":
        primary = replace(primary, declaration=replace(primary.declaration, owner_ref="not.the.producer"))
    elif change == "root":
        data["build"]["root"] = "east"
    elif change == "version":
        data["key"]["exact_version"] = "2"
    elif change == "producer":
        del data["producer_sources"]["scenario/environment_substrate/validation.py"]
    elif change == "patch_unit":
        data["recipes"][0]["patches"][0]["unit"] = "km"
    elif change == "output":
        data["normalized_manifest_sha256"] = "b" * 64
    else:
        index = 0 if change == "leaf" else -1
        node = data["recipes"][index]
        if change == "leaf":
            del node["inputs"][0]["selection"]["key"]["exact_version"]
        elif change == "edge":
            node["inputs"][0]["sha256"] = "a" * 64
        elif change == "unreachable":
            node["inputs"][0] = node["inputs"][1]
        else:
            node["inputs"][0]["selection"]["node"] = "joined"
    # Reissue all affected recipe digests, including changes to the shared producer map.
    for row, recipe in zip(data["build"]["nodes"], data["recipes"]):
        full = {**recipe, "producer_sources": data["producer_sources"]}
        row["recipe_sha256"] = _source("recipe", full).snapshot.sha256
    snapshot = _source("changed", data).snapshot
    altered = WorldResourceInput(replace(proof.declaration, content_pin=ContentPin("raw-file-sha256.v1", snapshot.sha256)),
                                 snapshot)
    resources = (primary, altered, *other)
    for prior in (None, previous):
        with pytest.raises(ValueError, match="invalid_lineage"):
            compile_world_resources(_definition(resources), resources, previous=prior)
    assert compile_world_bundle_scenario(previous).zone_count == 1


def test_reissued_in_process_cache_cannot_authorize_publication(population):
    source = _source("original", population)
    node = Node("selected", "include", (source,))
    compiled = compile_environment_composition(node)
    unrelated = _source("other", {**population, "manifest_id": "unrelated"}).snapshot
    forged = replace(compiled.products[0], manifest=unrelated)
    record = json.loads(compiled.build_record.data)
    record["nodes"][0]["manifest_sha256"] = unrelated.sha256
    reissued = replace(compiled, manifest=unrelated, products=(forged,), build_record=_source("record", record).snapshot)
    with pytest.raises(ValueError, match="previous_product_inventory_mismatch"):
        compile_environment_composition(node, previous=reissued)
    with pytest.raises(ValueError, match="previous_product_inventory_mismatch"):
        _selected_inputs(reissued)
    assert compile_environment_composition(node, previous=compiled).products[0] is compiled.products[0]


def test_published_composition_retains_derivation_after_source_retirement(tmp_path, population, monkeypatch):
    import ef_py
    from python.experiment.resolved_input_lock import project_compiled_scenario_dependencies
    from python.scenario.compiler import ScenarioCompiler, service
    from python.scenario.environment_substrate import composition
    from python.simulation.facade_batch import FacadeBatchBackend
    from tests.scenario.test_world_prefab_assembly import _anchor
    from tests.scenario.test_world_resource_bundle import _catalog_resources
    from tests.scenario.test_world_resource_publication import _build, _request, _save
    from tools.maintenance.world_resource_bundle import inspect_publication

    _, rectangle, plan = _anchor()
    left, right = _split(population)
    combined = Node("region", "compose", (left, right), manifest_id="combined")
    patch = Patch(rectangle["object_id"], ("geometry", "x"),
                  encode_codepoint_finite_json_bytes(rectangle["geometry"]["coordinates"]["x"]), b"120.0", "m")
    moved = Node("moved", "patch", (combined,), manifest_id="edited", patches=(patch,))
    root = Node("indexed", "derive", (moved,), projection_profile_id="terrain-rect-surface-v1",
                product_kinds=("surface_zone_index",))
    result = compile_environment_composition(root)
    request = _request(tmp_path, _selected_inputs(result, _catalog_resources()), plan=plan)
    published = _build(tmp_path, request)
    for source in request["inputs"].values():
        (tmp_path / source["path"]).unlink()
    (tmp_path / "request.json").unlink()
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    monkeypatch.setattr(composition, "compile_environment_composition", lambda *_: pytest.fail("rebuild on read"))
    monkeypatch.setattr(composition, "_patch", lambda *_: pytest.fail("replayed unretained input"))
    report = inspect_publication(tmp_path, published["selection_file"], published["selection_sha256"])
    proof = report["environment_lineage"]
    assert proof["build"] == json.loads(result.build_record.data)
    assert [row["operation"] for row in proof["recipes"]] == ["compose", "patch", "derive"]
    assert proof["recipes"][1]["patches"][0]["replacement"] == 120.0
    assert [row["sha256"] for row in proof["recipes"][0]["inputs"]] == [left.snapshot.sha256, right.snapshot.sha256]
    selection = published["world_bundle"]
    scenario = tmp_path / "scenario.json"
    _save(scenario, {"world_bundle": selection, "scenario_name": "published composition"})
    compiled = ScenarioCompiler.compile_path(str(scenario))
    products = compiled.instantiate()["meta"]["world_bundle"]["products"]
    receipt = next(row for row in products if row["role"] == "environment_lineage")
    facts = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path, require_exact_resources=True)
    assert set(facts) == {scenario.name, selection["manifest_file"], *selection["payload_files"]}
    lineage_path = next(tmp_path / name for name in facts if receipt["content_pin"]["digest"] in name)
    backend = FacadeBatchBackend(compiled_scenario=compiled)
    try:
        first = backend.reset()
        assert first.observations[0].x == pytest.approx(120.0)
        lineage_path.write_bytes(lineage_path.read_bytes() + b" ")
        with pytest.raises(ValueError):
            ScenarioCompiler.compile_path(str(scenario))
        stepped = backend.step({first.entity_keys[0]: ef_py.PilotAction()})
        assert stepped.observations[0].sim_time > first.observations[0].sim_time
    finally:
        backend.close()
