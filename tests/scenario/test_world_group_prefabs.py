"""Retained World groups use the existing CSG compiler and native Relation owner."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from python.composition.byte_facts import RawFileSnapshot
from python.experiment.resolved_input_lock import project_compiled_scenario_dependencies
from python.scenario.compiler import ScenarioCompiler, compile_world_bundle_scenario, service
from python.scenario.world_resources import read_compiled_world_bundle
from tests.scenario.test_world_resource_bundle import _bundle, _publish, _resource, _resources

ROOT = Path(__file__).resolve().parents[2]


def _group(group_id="G"):
    # Select the actual maintained CSG domain data; only select its first two
    # surface rows and a local guide so no geodetic frame is inferred.
    data = json.loads((ROOT / "scenarios/naval/csg/csg_s1_ford_mirror_v1.json").read_text())
    group = data["groups"][0]
    group.update(group_id=group_id, guide={"pos": [0, 0, 0], "axis_deg": 0}, branches={})
    group["members"] = group["members"][:2]
    group["transit"] = {"guide_member_id": "cvn78", "speed_mps": 5,
                        "arrival_radius_m": 10, "waypoint_offsets_m": [[0, 1000], [1000, 1000]]}
    return group


def _inputs(*groups):
    return (*_resources(prefab=False), _resource("fleet", "scenario.prefab", {"groups": list(groups)}))


def test_retained_group_bytes_expand_once_and_do_not_rebuild_environment():
    resources = _inputs(_group())
    first = _bundle(resources)
    group = _group()
    group["members"][1]["station"]["range_m"] += 500
    changed = _inputs(group)
    incremental, clean = _bundle(changed, first), _bundle(changed)
    assert incremental.manifest.data == clean.manifest.data
    for role in ("environment_manifest", "zone_projection", "derived_products"):
        assert incremental.product(role) is first.product(role)
    assert incremental.product("prefab:fleet").snapshot.data == changed[-1].snapshot.data
    assert first.product("prefab:fleet").snapshot.data == resources[-1].snapshot.data
    loaded = read_compiled_world_bundle(
        RawFileSnapshot(Path("absent/bundle"), first.manifest.data),
        [RawFileSnapshot(Path("absent") / str(i), p.snapshot.data) for i, p in enumerate(first.products)],
        expected=first.declaration,
    )
    before = compile_world_bundle_scenario(loaded)
    after = compile_world_bundle_scenario(incremental)
    assert before.entity_count == after.entity_count == 2
    assert before.zone_count == after.zone_count == 1
    assert "groups" not in before.instantiate()
    assert before.runtime_metadata.meta_config["csg"]["groups"][0]["ships"][1]["entity_names"] == ["G__ddg96"]
    assert before.instantiate()["entities"][1]["pos"] != after.instantiate()["entities"][1]["pos"]
    again = ScenarioCompiler.compile_data(before.instantiate())
    assert again.entity_count == 2 and again.runtime_metadata.meta_config == before.runtime_metadata.meta_config


@pytest.mark.parametrize("conflict", ["root_group", "two_prefabs", "generated_entity", "member", "host", "frame", "source"])
def test_selected_group_conflicts_remain_with_the_existing_domain_owner(conflict):
    group = _group()
    base = {}
    inputs = _inputs(group)
    if conflict == "root_group":
        base["groups"] = [copy.deepcopy(group)]
    elif conflict == "two_prefabs":
        inputs += (_resource("second", "scenario.prefab", {"groups": [group]}),)
    elif conflict == "generated_entity":
        base["entities"] = [{"name": "G__cvn78", "type": "Ship", "side": "Blue"}]
    elif conflict == "member":
        group["members"].append(copy.deepcopy(group["members"][0]))
    elif conflict == "host":
        group["members"][1].pop("station")
        group["members"][1]["embarked_on"] = "absent"
    elif conflict == "frame":
        group["guide"] = {"geo": {"latitude_deg": 21, "longitude_deg": 125}}
    else:
        group["oob_ref"] = "missing-owner-source.md"
    if conflict in {"member", "host", "frame", "source"}:
        inputs = _inputs(group)
    bundle = _bundle(inputs)
    retained = bundle.manifest.data
    with pytest.raises(ValueError):
        compile_world_bundle_scenario(bundle, scenario_data=base)
    assert bundle.manifest.data == retained
    assert compile_world_bundle_scenario(_bundle(_inputs(_group()))).entity_count == 2


@pytest.mark.parametrize("field", ["imports", "environment", "meta", "objectives"])
def test_group_support_does_not_admit_other_strict_prefab_directives(field):
    value = {"groups": [_group()], field: [] if field in {"imports", "objectives"} else {}}
    bundle = _bundle((*_resources(prefab=False), _resource("fleet", "scenario.prefab", value)))
    with pytest.raises(ValueError, match="prefab_shape_unsupported"):
        compile_world_bundle_scenario(bundle)


def test_nested_ordinary_import_keeps_group_occurrences_and_existence_facts(tmp_path, monkeypatch):
    group = _group()
    source = tmp_path / "oob.md"
    source.write_text("existing source")
    group["oob_ref"] = "oob.md#row"
    (tmp_path / "leaf.json").write_text(json.dumps({"groups": [group]}))
    (tmp_path / "branch.json").write_text(json.dumps({"imports": [{"file": "leaf.json"}]}))
    path = tmp_path / "scenario.json"
    path.write_text(json.dumps({"imports": [{"file": "branch.json"}]}))
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    ScenarioCompiler.clear_cache()
    try:
        compiled = ScenarioCompiler.compile_path(str(path))
        assert compiled.entity_count == 2
        assert compiled.imported_files == tuple(str(tmp_path / n) for n in ("branch.json", "leaf.json"))
        assert compiled.dependency_existence_paths == (str(source),)
        facts = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
        assert facts["oob.md"] == {"role": "existence_prerequisite", "exists": True}
        source.write_text("source edits remain existence-only, not exact provenance")
        assert compiled.is_fresh()
        # Repeated selected group identities fail; no silent last occurrence.
        path.write_text(json.dumps({"imports": [{"file": "branch.json"}, {"file": "leaf.json"}]}))
        with pytest.raises(ValueError, match="duplicate"):
            ScenarioCompiler.compile_path(str(path))
        assert compiled.entity_count == 2
    finally:
        ScenarioCompiler.clear_cache()


def test_file_bundle_lock_retains_resource_reads_and_csg_source_prerequisite(tmp_path, monkeypatch):
    group = _group()
    source = tmp_path / "oob.md"
    source.write_text("existing source")
    group["oob_ref"] = source.name + "#row"
    bundle = _bundle(_inputs(group))
    selection = _publish(tmp_path, bundle)
    path = tmp_path / "scenario.json"
    path.write_text(json.dumps({"world_bundle": selection}))
    monkeypatch.setattr(service, "REPO_ROOT", str(tmp_path))
    ScenarioCompiler.clear_cache()
    try:
        compiled = ScenarioCompiler.compile_path(str(path))
        assert compiled.entity_count == 2 and compiled.zone_count == 1
        facts = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
        assert set(facts) == {path.name, source.name, selection["manifest_file"], *selection["payload_files"]}
        assert facts[source.name] == {"role": "existence_prerequisite", "exists": True}
        assert sum(f.role == "resource" for f in compiled.semantic_dependency_facts) == 1 + len(bundle.products)
        assert compiled.instantiate()["meta"]["world_bundle"]["manifest_pin"] == selection["manifest_pin"]
        source.unlink()  # Exact test-owned source, not a retained payload.
        assert not compiled.is_fresh()
        with pytest.raises(ValueError, match="existing repository file"):
            ScenarioCompiler.compile_path(str(path))
        assert compiled.entity_count == 2
    finally:
        ScenarioCompiler.clear_cache()


def test_world_groups_reach_actual_native_station_owner_and_independent_world():
    from python.rl.runtime.simulation_provider import create_scenario_runtime_adapter
    from python.scenario.runtime.csg_transit import CsgTransitController
    from python.simulation.facade_batch import FacadeBatchBackend

    bundle = _bundle(_inputs(_group()))
    compiled = compile_world_bundle_scenario(bundle, scenario_data={"environment": {"time_step": 0.5}})
    sibling = FacadeBatchBackend(database_path=str(ROOT / "examples/config/database"), compiled_scenario=compiled)
    adapter = create_scenario_runtime_adapter(1)
    assert adapter.load_database(str(ROOT / "examples/config/database"))
    loader = adapter.make_scenario_loader(0)
    sibling.seed(202)
    try:
        initial = sibling.reset()
        assert len(initial.entity_keys) == 2
        loader.load_compiled_scenario(compiled, seed=101)
        controller = CsgTransitController(loader)
        assert len(controller.groups) == 1
        controller.step()
        loader.sim.step()
        controller.step()
        assert controller.groups[0]["stations_initialized"]
        member = loader.entities["G__ddg96"]
        guide = loader.entities["G__cvn78"]
        view = adapter.facade.read_station_relations(0, [member])
        assert len(view.edges) == 1
        edge = view.edges[0]
        assert edge.reference_entity_id == guide
        assert edge.station_radius_m == pytest.approx(22000, abs=1)
        for _ in range(3):
            controller.step()
            loader.sim.step()
        assert adapter.facade.station_relations_are_current(view)
        final = sibling.snapshot()
        assert [o.sim_time for o in final.observations] == [o.sim_time for o in initial.observations]
        assert not sibling.facade.runtime_world_ref_is_current(adapter.facade.runtime_world_ref(0))
    finally:
        sibling.close()
