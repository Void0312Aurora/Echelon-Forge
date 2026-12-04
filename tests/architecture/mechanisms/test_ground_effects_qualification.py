"""Second-domain qualification through real shared native Ground effects owners."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

import pytest

from python.mechanisms.air_perception import (
    AIR_PERCEPTION_OWNER_SCHEMA_VOCABULARY,
    air_perception_qualification_graph,
)
from python.mechanisms.ground_effects import (
    AIR_GROUND_SCHEMA_REGISTRY,
    EFFECTS_OWNER,
    GROUND_EFFECTS_OWNER_SCHEMA_VOCABULARY,
    GROUND_EFFECTS_STAGE_BINDINGS,
    ground_effects_qualification_graph,
    project_ground_effects_qualification,
)
from python.mechanisms.ports import (
    MechanismGraphError,
    SchemaVocabularyEntry,
    compile_mechanism_graph,
)
from python.runtime_bootstrap import ensure_repo_imports

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def native_owners():
    ensure_repo_imports()
    import ef_py

    runtime = ef_py.WorldBatchRuntime(1)
    return ef_py, runtime, {
        item.node_id: item for item in runtime.maintained_stage_node_manifests()
    }


def test_ground_graph_projects_exact_native_owner_fields_and_packet_handoff(native_owners):
    _, _, manifests = native_owners
    graph = ground_effects_qualification_graph()
    projection = project_ground_effects_qualification(manifests)
    assert graph.valid
    assert len(graph.nodes) == 2 and len(graph.edges) == 1
    assert graph.external_inputs == {"effects.event", "effects.munition"}
    assert graph.schema_vocabulary_digest == AIR_GROUND_SCHEMA_REGISTRY.identity_digest
    assert projection.qualification_only and not projection.executable
    assert projection.edge_bindings == graph.edges
    assert projection.graph_identity_digest == graph.identity_digest
    for contract in projection.node_contracts:
        manifest = manifests[GROUND_EFFECTS_STAGE_BINDINGS[contract.node_id]]
        assert contract.stage_node_id == manifest.node_id
        assert contract.owner_module == manifest.owner_module
        assert "native_system" not in contract.owner_contract
        for field, frozen_value in contract.owner_contract.items():
            native_value = getattr(manifest, field)
            assert frozen_value == (
                tuple(native_value) if isinstance(native_value, list) else native_value
            )
        spec = dict(graph.nodes)[contract.node_id]
        assert {port.schema for port in spec.inputs} <= set(manifest.input_packets)
        assert {port.schema for port in spec.outputs} <= set(manifest.output_packets)
    effects = projection.node_contracts[0].owner_contract
    observation = projection.node_contracts[1].owner_contract
    assert "DamageReport" in effects["output_packets"]
    assert "DamageReport" in observation["input_packets"]
    assert effects["write_state_shards"] == ("damage",)
    assert observation["write_state_shards"] == ("observation",)
    assert effects["clock_domain"] == "event_driven_effects_resolution"
    assert observation["required_barriers"] == ("window_commit", "export")
    assert graph.identity_digest == "930e56e8c4ec414ae67cdaf3f00f2d19d545db9824fdeaba1d2937d887bda422"
    assert projection.manifest_registry_digest == "51cb612a8b88ecd730ee5cc2c274c83cfa528313026f025ecf6bdcd1bcc3183b"
    assert projection.identity_digest == "6a643c4d8a6e2d7f4ab68980815c51eaebe93375028fb3b5b47e1521a72a665f"


def test_air_ground_registry_and_combined_selection_have_deterministic_identity():
    registry = AIR_GROUND_SCHEMA_REGISTRY
    reordered = replace(registry, vocabularies=tuple(reversed(registry.vocabularies)))
    assert registry.as_dict() == reordered.as_dict()
    assert registry.identity_digest == reordered.identity_digest
    assert registry.identity_digest == "2c1e0531c82d0e403831f61d640550080dc6cafe0306a7895d10540b1973252d"
    assert len(registry.entries) == 10
    assert registry.schema_names == (
        AIR_PERCEPTION_OWNER_SCHEMA_VOCABULARY.schema_names
        | GROUND_EFFECTS_OWNER_SCHEMA_VOCABULARY.schema_names
    )
    config = json.loads(
        (ROOT / "tests/fixtures/mechanisms/air_perception_qualification.json").read_text(
            encoding="utf-8"
        )
    )
    air = air_perception_qualification_graph(config)
    ground = ground_effects_qualification_graph()
    nodes = {**dict(air.nodes), **dict(ground.nodes)}
    edges = (*air.edges, *ground.edges)
    inputs = air.external_inputs | ground.external_inputs
    mixed = compile_mechanism_graph(
        "qualification.air_ground.selection", nodes, edges,
        external_inputs=inputs, schema_vocabulary=registry,
    )
    reordered_graph = compile_mechanism_graph(
        mixed.graph_id, dict(reversed(tuple(nodes.items()))), tuple(reversed(edges)),
        external_inputs=inputs, schema_vocabulary=reordered,
    )
    assert mixed.valid and reordered_graph.valid
    assert len(mixed.nodes) == 5 and len(mixed.edges) == 3
    assert mixed.identity_digest == reordered_graph.identity_digest
    assert mixed.schema_vocabulary_digest == registry.identity_digest
    revised = replace(registry, vocabularies=(
        AIR_PERCEPTION_OWNER_SCHEMA_VOCABULARY,
        replace(GROUND_EFFECTS_OWNER_SCHEMA_VOCABULARY, version="2"),
    ))
    assert ground_effects_qualification_graph(schema_vocabulary=revised).identity_digest != (
        ground.identity_digest
    )
    # Selecting the merged vocabulary does not mutate the existing Air lane.
    assert air_perception_qualification_graph(config).as_dict() == air.as_dict()
    assert air.identity_digest == "5d6e796479250b6dd2ea0b4e0c8474d41705602839d6612bff749f934f747abe"


@pytest.mark.parametrize("claiming_domain", ["air", "ground"])
def test_cross_domain_owner_collision_fails_before_graph_compilation(claiming_domain):
    air = AIR_PERCEPTION_OWNER_SCHEMA_VOCABULARY
    ground = GROUND_EFFECTS_OWNER_SCHEMA_VOCABULARY
    if claiming_domain == "ground":
        ground = replace(ground, entries=(
            *ground.entries, SchemaVocabularyEntry(air.entries[0].schema, EFFECTS_OWNER),
        ))
    else:
        air = replace(air, entries=(
            *air.entries, SchemaVocabularyEntry("DamageReport", air.entries[0].owner_ref),
        ))
    with pytest.raises(ValueError, match="schema registry owner conflict"):
        replace(AIR_GROUND_SCHEMA_REGISTRY, vocabularies=(air, ground))


def test_ground_schemas_require_the_second_owner_vocabulary():
    rejected = ground_effects_qualification_graph(
        schema_vocabulary=AIR_PERCEPTION_OWNER_SCHEMA_VOCABULARY
    )
    assert not rejected.valid
    assert {item.code for item in rejected.diagnostics} == {"mechanism.schema_unknown"}


def test_ground_projection_rejects_stale_native_policy_under_unchanged_node_id(native_owners):
    _, runtime, manifests = native_owners
    baseline = project_ground_effects_qualification(manifests)
    exported = baseline.as_dict()
    effects = manifests["effects_damage.v1"]
    effects.read_snapshot_policy = "pre_window"
    changed = project_ground_effects_qualification(manifests)
    assert changed.manifest_registry_digest != baseline.manifest_registry_digest
    assert changed.graph_identity_digest == baseline.graph_identity_digest
    assert baseline.as_dict() == exported
    with pytest.raises(MechanismGraphError, match="mechanism.native_stage_manifest_stale"):
        project_ground_effects_qualification(
            manifests, expected_manifest_registry_digest=baseline.manifest_registry_digest,
        )
    fresh = {item.node_id: item for item in runtime.maintained_stage_node_manifests()}
    assert fresh[effects.node_id].read_snapshot_policy == "committed"
    assert project_ground_effects_qualification(
        fresh, expected_manifest_registry_digest=baseline.manifest_registry_digest,
    ).as_dict() == exported


@pytest.mark.parametrize("change", ["missing", "owner", "packet"])
def test_ground_projection_rejects_missing_or_unrelated_owner_evidence(native_owners, change):
    _, _, manifests = native_owners
    effects = manifests["effects_damage.v1"]
    if change == "missing":
        del manifests[effects.node_id]
        code = "mechanism.native_stage_manifest_missing"
    elif change == "owner":
        effects.owner_module = "src/systems/domains/ground/damage_system_ground.h"
        code = "mechanism.native_stage_owner_mismatch"
    else:
        effects.output_packets = ["DiagnosticsTrace"]
        code = "mechanism.native_stage_packet_mismatch"
    with pytest.raises(MechanismGraphError, match=code):
        project_ground_effects_qualification(manifests)


def test_dedicated_ground_stages_are_installed_but_not_manifest_qualified(native_owners):
    ef_py, _, manifests = native_owners
    evidence = ef_py.RuntimeFacade(1).export_composition_evidence()
    assert evidence.available
    topology = json.loads(evidence.cpu_scheduler_topology_json[0])["topology"]
    installed = {item["node"]: item["owner"] for item in topology["installed_factory_nodes"]}
    assert installed["::GroundDamageStateUpdate"] == "builtin.system.ground_damage"
    assert installed["::GroundInfantryMovement"] == "builtin.system.ground_infantry_movement"
    assert not any("/ground/" in item.owner_module for item in manifests.values())
    # No fabricated one-to-one mapping from a shared manifest to either tick.
    assert set(GROUND_EFFECTS_STAGE_BINDINGS.values()) == {
        "effects_damage.v1", "observation_export.v1",
    }


def test_native_ground_effects_produce_the_qualified_damage_report_type(native_owners, record_property):
    ef_py, _, manifests = native_owners
    projection = project_ground_effects_qualification(manifests)
    sim = ef_py.SimulationKernel()
    assert sim.load_database(str(ROOT / "examples/config/database"))
    target = sim.spawn_unit(
        ef_py.Side.Blue, "Ground_Platoon_MVP", 100., 250., 0., 37., 0., 0., 0., 0., 0.,
    )
    attacker = sim.spawn_unit(
        ef_py.Side.Red, "Ground_Platoon_MVP", 400., 250., 0., 0., 0., 0., 0., 0., 0.,
    )
    assert target and attacker
    before = sim.get_unit_damage_state(target)
    assert sim.debug_apply_local_proximity_hit(attacker, target, 0.2, 0.1, 0., 120., 80.)
    after = sim.get_unit_damage_state(target)
    assert after[0] < before[0]  # Mission and survivability, not calibrated lethality.
    assert after[3] < before[3]
    recent = sim.export_recent_engagement_events()
    assert len(recent.effects_events) == len(recent.damage_reports) == 1
    report = recent.damage_reports[0]
    event = recent.effects_events[0]
    assert isinstance(report, ef_py.DamageReport)
    assert isinstance(event, ef_py.EffectsEvent)
    assert report.source_event_id == event.event_id
    assert report.target.entity_id == event.target.entity_id == target
    assert "DamageReport" in projection.node_contracts[0].owner_contract["output_packets"]
    record_property("native_report_producer_node_id", report.producer_node_id)
    # The diagnostic native call executes; the authored graph remains static.
    assert not projection.executable
