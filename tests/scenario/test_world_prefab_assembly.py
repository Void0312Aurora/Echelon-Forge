"""Pinned, recursive prefab plans consumed by the original Scenario owners."""
from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from python.composition.byte_facts import RawFileSnapshot
from python.composition.declarations import ContentPin
from python.composition.identity import encode_codepoint_finite_json_bytes
from python.composition.references import ExplicitReference
from python.experiment.resolved_input_lock import project_compiled_scenario_dependencies
from python.scenario.compiler import ScenarioCompiler, compile_world_bundle_scenario, service
from python.scenario.world_prefabs import ASSEMBLY_KIND, OUTPUT_ROOT
from python.scenario.world_resources import RAW_PROFILE, compile_world_resources, read_compiled_world_bundle
from tests.scenario.test_world_group_prefabs import _group
from tests.scenario.test_world_resource_bundle import (
    _bundle, _catalog_resources, _definition, _publish, _resource, _resources, _terrain_resources,
)


def _compile(resources, plan, *, previous=None):
    definition = _definition(resources)
    nodes = tuple(_resource(name, ASSEMBLY_KIND, recipe) for name, recipe in plan.items())
    refs = tuple(ExplicitReference(
        definition.key, "assembly:" + node.declaration.key.local_id, node.declaration.key,
        ASSEMBLY_KIND, node.declaration.content_pin,
    ) for node in nodes)
    return compile_world_resources(replace(definition, references=definition.references + refs),
                                   (*resources, *nodes), previous=previous)


def _node(operation, *inputs, **parameters):
    return {"operation": operation, "inputs": list(inputs), **parameters}


def _aircraft(name, altitude=1100):
    return {"name": name, "type": "Aircraft", "side": "Blue", "is_agent": True,
            "pos": [0, 0, altitude], "vel": [0, 180, 0], "heading": 0}


def _pair(altitude=1100):
    return (*_resources(), _resource("second", "scenario.prefab", {"entities": [_aircraft("Second", altitude)]}))


def _plan():
    return {
        "root": _node("compose", "assembly:right", "assembly:turned"),
        "left": _node("include", "prefab:aircraft"),
        "turned": _node("patch", "assembly:left", entity="Lead", property="heading", expected=0,
                        replacement=75, unit="deg"),
        "right": _node("include", "prefab:second"),
    }


def test_nested_order_incremental_reuse_historical_read_and_detachment():
    plan = _plan()
    first = _compile(_pair(), plan)
    changed = _compile(_pair(1900), plan, previous=first)
    clean = _compile(_pair(1900), dict(reversed(plan.items())))
    assert changed.manifest.data == clean.manifest.data
    for role in ("environment_manifest", "zone_projection", "derived_products", "assembled:left", "assembled:turned"):
        assert changed.product(role) is first.product(role)
    for role in ("assembled:right", OUTPUT_ROOT):
        assert changed.product(role) is not first.product(role)
    retained = read_compiled_world_bundle(
        first.manifest, tuple(replace(row.snapshot, path=Path("absent") / str(i))
                              for i, row in enumerate(first.products)), expected=first.declaration,
    )
    old = compile_world_bundle_scenario(retained).instantiate()
    assert [row["name"] for row in old["entities"]] == ["Second", "Lead"]
    assert old["entities"][1]["heading"] == 75
    assert old["entities"][0]["pos"][2] == 1100
    old["entities"][0]["pos"][2] = -1
    assert compile_world_bundle_scenario(retained).instantiate()["entities"][0]["pos"][2] == 1100
    assert compile_world_bundle_scenario(changed).instantiate()["entities"][0]["pos"][2] == 1900
    assert json.loads(first.product("prefab:aircraft").snapshot.data)["entities"][0]["heading"] == 0


def test_explicit_overlay_replaces_only_named_conflict_before_group_expansion():
    group = _group()
    inputs = (*_resources(), _resource("adjust", "scenario.prefab", {"entities": [_aircraft("Lead", 1700)]}),
              _resource("fleet", "scenario.prefab", {"groups": [group]}))
    plan = {"fixed": _node("overlay", "prefab:aircraft", "prefab:adjust", replace_entities=["Lead"]),
            "root": _node("compose", "assembly:fixed", "prefab:fleet")}
    bundle = _compile(inputs, plan)
    result = compile_world_bundle_scenario(bundle)
    assert result.entity_count == 3
    assert next(e for e in result.instantiate()["entities"] if e["name"] == "Lead")["pos"] == [0, 0, 1700]
    assert result.runtime_metadata.meta_config["csg"]["groups"][0]["ships"][1]["entity_names"] == ["G__ddg96"]
    with pytest.raises(ValueError, match="duplicate"):
        compile_world_bundle_scenario(bundle, scenario_data={"groups": [group]})
    for targets in ([], ["Other"], ["Lead", "Lead"]):
        plan["fixed"]["replace_entities"] = targets
        with pytest.raises(ValueError, match="explicit_conflict_targets"):
            _compile(inputs, plan, previous=bundle)
    plan["fixed"] = _node("compose", "prefab:aircraft", "prefab:adjust")
    with pytest.raises(ValueError, match="entity_conflict"):
        _compile(inputs, plan, previous=bundle)
    assert compile_world_bundle_scenario(bundle).entity_count == 3


@pytest.mark.parametrize(("change", "reason"), [
    ("root", "root_required"), ("loop", "invalid_dependency_graph"), ("missing", "unknown_input"),
    ("orphan", "unconsumed_selection"), ("file", "closed_operation"), ("duplicate", "invalid_inputs"),
    ("stale", "precondition_failed"), ("unit", "property_or_unit"), ("property", "property_or_unit"),
    ("type", "invalid_value"), ("entity", "entity_missing"), ("foreign", "unknown_input"),
])
def test_malformed_plan_rejects_without_changing_previous(change, reason):
    plan = _plan()
    original = _compile(_pair(), plan)
    before = original.manifest.data
    if change == "root":
        del plan["root"]
    elif change == "loop":
        plan["left"]["inputs"] = ["assembly:root"]
    elif change == "missing":
        plan["left"]["inputs"] = ["prefab:absent"]
    elif change == "orphan":
        plan["unselected"] = _node("include", "prefab:second")
    elif change == "file":
        plan["left"]["file"] = "external.json"
    elif change == "duplicate":
        plan["root"]["inputs"] *= 2
    elif change == "foreign":
        plan["right"]["inputs"] = ["environment"]
    else:
        plan["turned"].update({"stale": {"expected": 99}, "unit": {"unit": "rad"},
                               "property": {"property": "type"}, "type": {"replacement": True},
                               "entity": {"entity": "absent"}}[change])
    with pytest.raises(ValueError, match=reason):
        _compile(_pair(), plan, previous=original)
    assert original.manifest.data == before
    assert compile_world_bundle_scenario(original).entity_count == 2


def test_historical_reader_recomputes_required_nested_dependency_inventory():
    bundle = _compile(_pair(), _plan())
    metadata = json.loads(bundle.manifest.data)
    root = next(row for row in metadata["products"] if row["role"] == OUTPUT_ROOT)
    assert {item["slot"] for item in root["input_pins"]} == {"assembly:root", "assembled:right", "assembled:turned"}
    root["input_pins"] = [item for item in root["input_pins"] if item["slot"] != "assembled:right"]
    manifest = RawFileSnapshot(Path("reissued"), encode_codepoint_finite_json_bytes(metadata))
    selected = replace(bundle.declaration, content_pin=ContentPin(RAW_PROFILE, manifest.sha256))
    with pytest.raises(ValueError, match="product_input_inventory_mismatch"):
        read_compiled_world_bundle(manifest, [p.snapshot for p in bundle.products], expected=selected)


def _reissue(bundle, replacements):
    """Reissue a coherent publication, including the independent new selection."""
    products = tuple(replacements.get(row.role, row) for row in bundle.products)
    metadata = json.loads(bundle.manifest.data)
    metadata["products"] = [row.to_metadata() for row in products]
    manifest = RawFileSnapshot(Path("reissued.json"), encode_codepoint_finite_json_bytes(metadata))
    declaration = replace(bundle.declaration, content_pin=ContentPin(RAW_PROFILE, manifest.sha256))
    return replace(bundle, manifest=manifest, declaration=declaration, products=products)


def _relabel(row, value):
    snapshot = RawFileSnapshot(row.snapshot.path, encode_codepoint_finite_json_bytes(value))
    declaration = replace(row.declaration, content_pin=ContentPin(RAW_PROFILE, snapshot.sha256))
    return replace(row, snapshot=snapshot, declaration=declaration)


@pytest.mark.parametrize("intermediate", [False, True])
def test_reissued_inconsistent_replay_fails_read_consumption_and_incremental_reuse(intermediate):
    original = _compile(_pair(), _plan())
    plan = _plan()
    plan["turned"]["replacement"] = 99
    other = _compile(_pair(), plan)
    # In the second case even the parent's recipe and input pins agree with
    # the new intermediate bytes. Only the intermediate's own operation differs.
    if intermediate:
        role = "assembled:turned"
        replacements = {
            role: _relabel(original.product(role), json.loads(other.product(role).snapshot.data)),
            OUTPUT_ROOT: other.product(OUTPUT_ROOT),
        }
    else:
        role = OUTPUT_ROOT
        replacements = {role: _relabel(original.product(role), json.loads(other.product(role).snapshot.data))}
    changed = _reissue(original, replacements)
    reason = "assembled_prefab_mismatch:" + role
    with pytest.raises(ValueError, match=reason):
        read_compiled_world_bundle(changed.manifest, [p.snapshot for p in changed.products],
                                   expected=changed.declaration)
    with pytest.raises(ValueError, match=reason):
        compile_world_bundle_scenario(changed)
    with pytest.raises(ValueError, match=reason):
        _compile(_pair(), _plan(), previous=changed)
    assert compile_world_bundle_scenario(original).instantiate()["entities"][1]["heading"] == 75


@pytest.mark.parametrize(("role", "field"), [
    ("zone_projection", "manifest_id"), ("zone_projection", "profile_id"),
    ("derived_products", "source_manifest_id"), ("derived_products", "request"),
    ("derived_products", "products"),
])
def test_retained_environment_products_must_belong_to_selected_definition(role, field):
    original = _compile(_pair(), _plan())
    row = original.product(role)
    value = json.loads(row.snapshot.data)
    if field == "request":
        value[field]["source_projection_profile_id"] = "other"
    elif field == "products":
        value[field][0]["source_manifest_id"] = "other"
    else:
        value[field] = "other"
    changed = _reissue(original, {role: _relabel(row, value)})
    with pytest.raises(ValueError, match="(derived|projection)_source_mismatch"):
        read_compiled_world_bundle(changed.manifest, [p.snapshot for p in changed.products],
                                   expected=changed.declaration)


def test_shared_leaf_branch_order_and_history_do_not_require_live_producers(monkeypatch):
    from python.scenario import world_resources

    plan = {
        "left": _node("patch", "prefab:aircraft", entity="Lead", property="heading",
                      expected=0, replacement=45, unit="deg"),
        "right": _node("patch", "prefab:aircraft", entity="Lead", property="heading",
                       expected=0, replacement=90, unit="deg"),
        "root": _node("overlay", "assembly:left", "assembly:right", replace_entities=["Lead"]),
    }
    first = _compile(_resources(), plan)
    plan["root"]["inputs"].reverse()
    second = _compile(_resources(), plan, previous=first)
    assert second.manifest.data == _compile(_resources(), plan).manifest.data
    assert second.product(OUTPUT_ROOT) is not first.product(OUTPUT_ROOT)
    for role in ("assembled:left", "assembled:right", "environment_manifest", "zone_projection", "derived_products"):
        assert second.product(role) is first.product(role)

    def no_build(*args, **kwargs):
        pytest.fail("historical selection consulted mutable producer inputs")

    for name in ("_producer_sources", "build_deterministic_generated_environment_manifest",
                 "build_world_zone_projection_setup_payload", "build_environment_derived_products"):
        monkeypatch.setattr(world_resources, name, no_build)
    for bundle, heading in ((first, 90), (second, 45)):
        historical = read_compiled_world_bundle(bundle.manifest, [p.snapshot for p in bundle.products],
                                                expected=bundle.declaration)
        assert compile_world_bundle_scenario(historical).instantiate()["entities"][0]["heading"] == heading


def _anchor():
    manifest = json.loads(_bundle().product("environment_manifest").snapshot.data)
    rectangle = next(obj for obj in manifest["objects"] if obj["geometry"]["geometry_type"] == "rect"
                     and any(c["family"] == "surface_material" for c in obj["components"]))
    plan = {"root": _node("derive", "assembly:selected", entity="Lead", object_id=rectangle["object_id"],
                          expected=[0, 0, 1200], unit="m"),
            "selected": _node("include", "prefab:aircraft")}
    return manifest, rectangle, plan


def test_environment_change_invalidates_real_derived_position_but_retains_other_branch():
    manifest, rect, plan = _anchor()
    inputs = _catalog_resources()[1:]
    first = _compile((_resource("environment", "environment.manifest", manifest), *inputs), plan)
    rect["geometry"]["coordinates"]["x"] += 15.0
    changed = (_resource("environment", "environment.manifest", manifest), *inputs)
    incremental = _compile(changed, plan, previous=first)
    assert incremental.manifest.data == _compile(changed, plan).manifest.data
    assert incremental.product("assembled:selected") is first.product("assembled:selected")
    assert incremental.product("unit_catalog") is first.product("unit_catalog")
    assert incremental.product(OUTPUT_ROOT) is not first.product(OUTPUT_ROOT)
    assert "manifest" in dict(incremental.product(OUTPUT_ROOT).input_pins)
    previous = compile_world_bundle_scenario(first).instantiate()
    current = compile_world_bundle_scenario(incremental).instantiate()
    assert current["entities"][0]["pos"][0] == previous["entities"][0]["pos"][0] + 15.0
    assert current["entities"][0]["pos"][0] == current["environment"]["zones"][0]["x"]
    plan["root"]["object_id"] = "absent"
    with pytest.raises(ValueError, match="rectangle_required"):
        _compile(changed, plan, previous=incremental)


def test_selected_terrain_catalog_nested_file_lock_and_independent_native_worlds(tmp_path, monkeypatch):
    import ef_py
    from python.simulation.facade_batch import FacadeBatchBackend

    _, rectangle, plan = _anchor()
    bundle = _compile(_terrain_resources(catalog=True), plan)
    selection = _publish(tmp_path, bundle)
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    file = tmp_path / "scenario.json"
    file.write_text(json.dumps({"world_bundle": selection, "scenario_name": "file-instance"}))
    compiled = ScenarioCompiler.compile_path(str(file))
    lock = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    assert set(lock) == {file.name, selection["manifest_file"], *selection["payload_files"]}
    other = compile_world_bundle_scenario(bundle, scenario_data={"scenario_name": "direct-instance"})
    assert compiled.runtime_metadata.meta_config == other.runtime_metadata.meta_config
    assert compiled.entity_count == other.entity_count == 1
    left = FacadeBatchBackend(compiled_scenario=compiled)
    right = FacadeBatchBackend(compiled_scenario=other)
    try:
        left.seed(101)
        right.seed(202)
        first, second = left.reset(), right.reset()
        xy = rectangle["geometry"]["coordinates"]
        for obs in (first.observations[0], second.observations[0]):
            assert (obs.x, obs.y, obs.z) == pytest.approx((xy["x"], xy["y"], 1200))
            assert obs.health == 73
        retained = right.facade.read_terrain_elevation(0, 0, 0)
        assert not left.facade.terrain_elevation_readout_is_current(retained)
        index = next(i for i, row in enumerate(bundle.products) if row.role == "assembly:selected")
        selected = tmp_path / selection["payload_files"][index]
        stamp = selected.stat()
        selected.write_text('{"operation":"include","inputs":["prefab:missing"]}')
        os.utime(selected, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        assert not compiled.is_fresh()
        with pytest.raises(ValueError, match="payload_prerequisite_missing"):
            ScenarioCompiler.compile_path(str(file))
        advanced = left.step({key: ef_py.PilotAction() for key in first.entity_keys})
        assert advanced.observations[0].sim_time > 0
        assert right.snapshot().observations[0].sim_time == 0
        assert right.facade.terrain_elevation_readout_is_current(retained)
    finally:
        left.close()
        right.close()
        ScenarioCompiler.clear_cache()
