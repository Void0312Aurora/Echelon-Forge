"""Pure-Python authoring/identity checks, not native execution admission proof."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from python.mechanisms.ports import (
    GraphEdge,
    MechanismBindingReference,
    MechanismGraphError,
    compile_mechanism_graph,
    compose_graph_as_mechanism,
)
from python.mechanisms.reference_physics import (
    BACKEND_REF,
    DRAG_GRAPH_ID,
    DRAG_NATIVE_STAGE_BINDINGS,
    HEATED_ROOM_GRAPH_ID,
    ROOM_COMPOSITE_ID,
    ROOM_GRAPH_ID,
    ROOM_INPUT_BINDINGS,
    ROOM_NATIVE_STAGE_BINDINGS,
    ROOM_OUTPUT_BINDINGS,
    graph_identity_json,
    graph_identity_payload,
    heated_room_graph,
    linear_drag_graph,
    project_reference_physics_qualification,
    room_temperature_graph,
)
from tools.maintenance import generate_reference_physics

ROOT = Path(__file__).resolve().parents[3]
HEADER = ROOT / "src/runtime/contracts/mechanisms/reference_physics.v1.generated.h"
GRAPH_FACTORIES = (room_temperature_graph, linear_drag_graph, heated_room_graph)
GRAPH_SHA256 = {
    ROOM_GRAPH_ID: "2592cc8dab387ab7206c52e8280d41f9b78861c8b8227bea161f4c7624b12e39",
    DRAG_GRAPH_ID: "922853cfbced70421901b88cbd65a93fcbdc6fd1a7a8712c3e5e5dd6e98b4847",
    HEATED_ROOM_GRAPH_ID: "fe8782182c92af0842b98700f9dc7078459e0fb5a7ff0e19a9019190990178b1",
}


def _recompile(graph, *, nodes=None, edges=None, external_inputs=None):
    return compile_mechanism_graph(
        graph.graph_id,
        dict(graph.nodes) if nodes is None else nodes,
        graph.edges if edges is None else edges,
        external_inputs=graph.external_inputs if external_inputs is None else external_inputs,
    )


def _room_composite(graph, *, input_bindings=ROOM_INPUT_BINDINGS):
    public = dict(heated_room_graph().nodes)["room"]
    return compose_graph_as_mechanism(
        graph,
        mechanism_id=ROOM_COMPOSITE_ID,
        version="1",
        inputs=public.inputs,
        outputs=public.outputs,
        input_bindings=input_bindings,
        output_bindings=ROOM_OUTPUT_BINDINGS,
    )


@pytest.mark.parametrize("factory", GRAPH_FACTORIES)
def test_reference_graphs_are_bounded_valid_and_per_second(factory):
    graph = factory()
    assert graph.valid and not graph.diagnostics
    assert graph.graph_id in {ROOM_GRAPH_ID, DRAG_GRAPH_ID, HEATED_ROOM_GRAPH_ID}
    assert graph.identity_digest == factory().identity_digest
    assert graph.identity_digest == GRAPH_SHA256[graph.graph_id]
    for _, node in graph.nodes:
        assert node.version == "1"
        assert node.backend_ref == BACKEND_REF == "cpu_exact.reference"
        assert node.clock == "per_second" and node.stateful
        assert all(port.visibility == "truth" for port in (*node.inputs, *node.outputs))


@pytest.mark.parametrize("factory", (room_temperature_graph, linear_drag_graph))
def test_environment_epoch_is_reference_package_start_not_global_simulation_start(factory):
    graph = factory()
    sample = dict(graph.nodes)["sample_environment"]
    assert sample.clock_policy["sampling_epoch"] == "reference_package_step_start_after_post_update"
    assert sample.clock_policy["dt_source"] == "world_time_step"
    assert sample.clock_policy["freshness"] == "per_step"
    assert "simulation_step_start" not in graph_identity_json(graph)


def test_room_has_four_actual_stages_explicit_heat_environment_and_prior_state():
    graph = room_temperature_graph()
    nodes = dict(graph.nodes)
    assert set(nodes) == {"sample_environment", "wall_heat_flow", "thermal_integrate", "publish"}
    assert graph.external_inputs == frozenset(
        {"sample_environment.ambient_temperature", "thermal_integrate.heater_power"}
    )
    assert nodes["sample_environment"].parameters == {}
    assert (
        nodes["sample_environment"].clock_policy["environment_owner"]
        == "IEnvironmentModel::get_atmosphere_at"
    )
    assert (
        nodes["sample_environment"].clock_policy["environment_field"]
        == "AtmosphericData.temperature"
    )
    assert nodes["sample_environment"].inputs[0].freshness == "per_step"
    assert nodes["wall_heat_flow"].parameters == {"conductance_w_per_k": 500.0}
    assert nodes["thermal_integrate"].parameters == {
        "thermal_capacity_j_per_k": 120000.0,
        "initial_temperature_k": 285.15,
    }
    assert nodes["thermal_integrate"].clock_policy["state_initializer"] == {
        "publish.temperature": "thermal_integrate.initial_temperature_k"
    }
    assert nodes["thermal_integrate"].clock_policy["parameter_units"] == {
        "thermal_capacity_j_per_k": "joule_per_kelvin",
        "initial_temperature_k": "kelvin",
    }
    assert {(edge.source_node, edge.target_node) for edge in graph.edges if not edge.delayed} == {
        ("sample_environment", "wall_heat_flow"),
        ("wall_heat_flow", "thermal_integrate"),
        ("thermal_integrate", "publish"),
    }
    assert {(edge.target_node, edge.target_port) for edge in graph.edges if edge.delayed} == {
        ("wall_heat_flow", "temperature"),
        ("thermal_integrate", "previous_temperature"),
    }


def test_room_temperature_heat_and_time_units_are_not_generic_tuning():
    nodes = dict(room_temperature_graph().nodes)
    for node in nodes.values():
        assert node.clock_policy["time_unit"] == "second"
        for port in (*node.inputs, *node.outputs):
            assert port.frame == "scalar"
            assert (port.schema, port.unit) in {
                ("Temperature.v1", "kelvin"),
                ("HeatFlow.v1", "watt"),
            }
            assert port.freshness in {"per_step", "published"}
    assert nodes["wall_heat_flow"].clock_policy["parameter_units"] == {
        "conductance_w_per_k": "watt_per_kelvin"
    }


def test_drag_declares_native_wind_and_spawn_owned_initial_state():
    graph = linear_drag_graph()
    nodes = dict(graph.nodes)
    assert set(nodes) == {"sample_environment", "linear_drag_force", "motion_integrate", "publish"}
    assert graph.external_inputs == frozenset({"sample_environment.wind"})
    assert nodes["sample_environment"].parameters == {}
    assert (
        nodes["sample_environment"].clock_policy["environment_owner"]
        == "IEnvironmentModel::get_atmosphere_at"
    )
    assert (
        nodes["sample_environment"].clock_policy["environment_field"]
        == "AtmosphericData.wind_velocity"
    )
    assert nodes["linear_drag_force"].parameters == {"drag_coefficient_kg_per_s": 2.0}
    assert nodes["motion_integrate"].parameters == {"mass_kg": 10.0}
    assert (
        nodes["motion_integrate"].clock_policy["state_initializer"]
        == "spawn_placement.position_and_velocity"
    )
    assert nodes["motion_integrate"].clock_policy["integration"] == "semi_implicit_euler_seconds"
    for node in nodes.values():
        for port in (*node.inputs, *node.outputs):
            assert port.frame == "local_enu"
            assert (port.schema, port.unit) in {
                ("Position3.v1", "meter"),
                ("Velocity3.v1", "meter_per_second"),
                ("Force3.v1", "newton"),
            }


@pytest.mark.parametrize("factory", (room_temperature_graph, linear_drag_graph))
def test_only_terminal_publish_owns_persistent_state(factory):
    graph = factory()
    for name, node in graph.nodes:
        if name == "publish":
            assert node.clock_policy["state_scope"] == "entity_published"
            assert node.clock_policy["persistent_state_shards"]
            assert node.clock_policy["publication"] == "window_commit_after_all_candidates_validate"
            assert node.clock_policy["failure"] == "retain_previous_published_snapshot"
        else:
            assert node.clock_policy["state_scope"] == "stage_scratch"
            assert node.clock_policy["persistent_state_shards"] == ()
    for edge in graph.edges:
        if edge.delayed:
            assert edge.source_node == edge.state_owner == "publish"
            assert edge.delay_windows == dict(graph.nodes)["publish"].delay_windows == 1


def test_heated_room_closes_the_exact_child_and_all_public_boundaries():
    child = room_temperature_graph()
    parent = heated_room_graph()
    nodes = dict(parent.nodes)
    assert set(nodes) == {"heater_source", "room"}
    assert parent.external_inputs == frozenset({"room.ambient_temperature"})
    assert nodes["heater_source"].parameters == {"power_w": 100.0}
    assert nodes["heater_source"].clock_policy["persistent_state_shards"] == ()
    assert nodes["heater_source"].clock_policy["value_source"] == "immutable_stage_parameter"
    composite = nodes["room"]
    assert composite == _room_composite(child)
    assert composite.parameters == {}
    assert composite.implementation_ref.startswith("composite:")
    assert composite.clock_policy["derived_from_graph"] == child.identity_digest
    assert set(ROOM_INPUT_BINDINGS.values()) == set(child.external_inputs)
    assert dict(ROOM_OUTPUT_BINDINGS) == {"temperature": "publish.temperature"}
    assert parent.edges == (GraphEdge("heater_source", "heater_power", "room", "heater_power"),)
    assert {port.name for port in composite.inputs} == {"ambient_temperature", "heater_power"}
    assert composite.outputs[0].name == "temperature"
    assert composite.outputs[0].freshness == "published"
    assert composite.delay_windows == 1
    # Independently reproduce the existing compose identity, including the
    # child digest and all external/internal boundary declarations.
    composite_payload = {
        "graph": child.identity_digest,
        "mechanism_id": ROOM_COMPOSITE_ID,
        "version": "1",
        "inputs": [port.__dict__ for port in composite.inputs],
        "outputs": [port.__dict__ for port in composite.outputs],
        "input_bindings": sorted(ROOM_INPUT_BINDINGS.items()),
        "output_bindings": sorted(ROOM_OUTPUT_BINDINGS.items()),
    }
    encoded = json.dumps(
        composite_payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    assert (
        composite.implementation_ref
        == "composite:" + hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    )


def test_child_parameter_change_changes_composite_and_parent_identity():
    child = room_temperature_graph()
    nodes = dict(child.nodes)
    nodes["wall_heat_flow"] = replace(
        nodes["wall_heat_flow"], parameters={"conductance_w_per_k": 600.0}
    )
    changed_child = _recompile(child, nodes=nodes)
    parent = heated_room_graph()
    parent_nodes = dict(parent.nodes)
    original_ref = parent_nodes["room"].implementation_ref
    parent_nodes["room"] = _room_composite(changed_child)
    changed_parent = _recompile(parent, nodes=parent_nodes)
    assert changed_child.valid and changed_parent.valid
    assert changed_child.identity_digest != child.identity_digest
    assert parent_nodes["room"].implementation_ref != original_ref
    assert changed_parent.identity_digest != parent.identity_digest


def test_composite_rejects_missing_external_boundary_without_relaxing_compiler():
    with pytest.raises(MechanismGraphError, match="cover every declared public input"):
        _room_composite(
            room_temperature_graph(),
            input_bindings={"ambient_temperature": "sample_environment.ambient_temperature"},
        )


@pytest.mark.parametrize("factory", GRAPH_FACTORIES)
def test_raw_canonical_identity_matches_independently_reconstructed_as_dict(factory):
    graph = factory()
    view = graph.as_dict()
    expected = {
        "schema_version": view["schema_version"],
        "graph_id": view["graph_id"],
        "nodes": {
            node["id"]: {
                **{key: value for key, value in node.items() if key != "id"},
                "required_capabilities": sorted(node["required_capabilities"]),
            }
            for node in view["nodes"]
        },
        "edges": sorted(
            view["edges"],
            key=lambda edge: (
                edge["source_node"],
                edge["source_port"],
                edge["target_node"],
                edge["target_port"],
                edge["delayed"],
                edge["delay_windows"],
                edge["state_owner"] or "",
            ),
        ),
        "external_inputs": view["external_inputs"],
    }
    assert graph_identity_payload(graph) == expected
    encoded = json.dumps(
        expected, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    assert encoded == graph_identity_json(graph)
    assert hashlib.sha256(encoded.encode("utf-8")).hexdigest() == graph.identity_digest
    assert "diagnostics" not in expected and "identity_digest" not in expected
    reordered = _recompile(
        graph, nodes=dict(reversed(graph.nodes)), edges=tuple(reversed(graph.edges))
    )
    assert reordered.identity_digest == graph.identity_digest
    assert graph_identity_json(reordered) == encoded


def test_identity_helper_returns_detached_data_and_rejects_forged_compiled_digest():
    graph = room_temperature_graph()
    detached = graph_identity_payload(graph)
    detached["nodes"]["wall_heat_flow"]["parameters"]["conductance_w_per_k"] = 0.0
    assert dict(graph.nodes)["wall_heat_flow"].parameters["conductance_w_per_k"] == 500.0
    with pytest.raises(MechanismGraphError, match="identity mismatch"):
        graph_identity_json(replace(graph, identity_digest="0" * 64))


def test_binding_overrides_preserve_shared_graph_and_separate_entity_parameter_identity():
    graph = room_temperature_graph()
    overrides = {"wall_heat_flow": {"conductance_w_per_k": 750.0}}
    first = MechanismBindingReference.from_graph("room.first", graph, overrides)
    second = MechanismBindingReference.from_graph(
        "room.second",
        graph,
        {
            "thermal_integrate": {
                "thermal_capacity_j_per_k": 240000.0,
                "initial_temperature_k": 293.15,
            },
        },
    )
    overrides["wall_heat_flow"]["conductance_w_per_k"] = 1.0
    assert first.graph_identity_digest == second.graph_identity_digest == graph.identity_digest
    assert first.parameter_overrides_sha256 != second.parameter_overrides_sha256
    assert first.identity_digest != second.identity_digest
    assert first.parameter_overrides_json == '{"wall_heat_flow":{"conductance_w_per_k":750.0}}'
    assert MechanismBindingReference(**first.as_dict()) == first
    assert dict(graph.nodes)["wall_heat_flow"].parameters["conductance_w_per_k"] == 500.0


@pytest.mark.parametrize(
    "overrides,match",
    (
        ({"sample_environment": {"ambient_temperature_k": 293.15}}, "parameter_unknown"),
        ({"thermal_integrate": {"heater_power": 0.0}}, "parameter_unknown"),
        ({"motion_integrate": {"initial_x": 1.0}}, "node_unknown"),
        ({"wall_heat_flow": {"conductance_w_per_k": True}}, "parameter_type_mismatch"),
    ),
)
def test_room_override_rejections_use_existing_binding_contract(overrides, match):
    with pytest.raises(MechanismGraphError, match=match):
        MechanismBindingReference.from_graph("invalid", room_temperature_graph(), overrides)


@pytest.mark.parametrize("value", (float("nan"), float("inf"), -float("inf")))
def test_nonfinite_overrides_are_rejected_by_existing_json_contract(value):
    with pytest.raises(ValueError, match="non-finite|JSON compliant"):
        MechanismBindingReference.from_graph(
            "invalid", room_temperature_graph(), {"wall_heat_flow": {"conductance_w_per_k": value}}
        )


def test_drag_and_heated_override_surface_has_no_hidden_environment_or_child_parameters():
    drag = linear_drag_graph()
    binding = MechanismBindingReference.from_graph(
        "drag",
        drag,
        {
            "linear_drag_force": {"drag_coefficient_kg_per_s": 4.0},
            "motion_integrate": {"mass_kg": 20.0},
        },
    )
    assert json.loads(binding.parameter_overrides_json)["motion_integrate"]["mass_kg"] == 20.0
    for bad in ({"motion_integrate": {"initial_x": 1.0}}, {"sample_environment": {"wind": 1.0}}):
        with pytest.raises(MechanismGraphError, match="parameter_unknown"):
            MechanismBindingReference.from_graph("bad.drag", drag, bad)
    heated = heated_room_graph()
    heat_binding = MechanismBindingReference.from_graph(
        "heater", heated, {"heater_source": {"power_w": 200.0}}
    )
    assert heat_binding.graph_identity_digest == heated.identity_digest
    with pytest.raises(MechanismGraphError, match="parameter_unknown"):
        MechanismBindingReference.from_graph(
            "bad.child", heated, {"room": {"conductance_w_per_k": 750.0}}
        )


def test_numeric_and_digest_override_invariants_are_the_existing_binding_contract():
    graph = room_temperature_graph()
    integer = MechanismBindingReference.from_graph(
        "same", graph, {"wall_heat_flow": {"conductance_w_per_k": 750}}
    )
    floating = MechanismBindingReference.from_graph(
        "same", graph, {"wall_heat_flow": {"conductance_w_per_k": 750.0}}
    )
    # Existing number defaults allow integer overrides, but canonical JSON does
    # not collapse their token syntax. Native owners must validate these bytes.
    assert integer.parameter_overrides_json != floating.parameter_overrides_json
    assert integer.parameter_overrides_sha256 != floating.parameter_overrides_sha256
    assert integer.graph_identity_digest == floating.graph_identity_digest
    with pytest.raises(MechanismGraphError, match="parameter_digest_mismatch"):
        MechanismBindingReference(**{**floating.as_dict(), "parameter_overrides_sha256": "0" * 64})
    with pytest.raises(MechanismGraphError, match="identity_mismatch"):
        MechanismBindingReference(**{**floating.as_dict(), "identity_digest": "0" * 64})
    with pytest.raises(MechanismGraphError, match="parameter_json_noncanonical"):
        MechanismBindingReference(
            **{**floating.as_dict(), "parameter_overrides_json": '{ "wall_heat_flow":{} }'}
        )


def test_reference_graph_creation_does_not_mutate_existing_air_or_ground_identity():
    from python.mechanisms.air_perception import air_perception_qualification_graph
    from python.mechanisms.ground_effects import ground_effects_qualification_graph

    config = json.loads(
        (ROOT / "tests/fixtures/mechanisms/air_perception_qualification.json").read_text(
            encoding="utf-8"
        )
    )
    before = (
        air_perception_qualification_graph(config).identity_digest,
        ground_effects_qualification_graph().identity_digest,
    )
    for factory in GRAPH_FACTORIES:
        assert graph_identity_json(factory())
    assert before == (
        air_perception_qualification_graph(config).identity_digest,
        ground_effects_qualification_graph().identity_digest,
    )


@pytest.mark.parametrize(
    "field,value,code",
    (
        ("unit", "degree_celsius", "mechanism.unit_incompatible"),
        ("frame", "body", "mechanism.frame_incompatible"),
        ("freshness", "stale", "mechanism.freshness_incompatible"),
        ("visibility", "agent_observation", "mechanism.truth_boundary_violation"),
    ),
)
def test_reference_edges_keep_existing_type_and_truth_fences(field, value, code):
    graph = room_temperature_graph()
    nodes = dict(graph.nodes)
    wall = nodes["wall_heat_flow"]
    nodes["wall_heat_flow"] = replace(
        wall, inputs=(replace(wall.inputs[0], **{field: value}), *wall.inputs[1:])
    )
    invalid = _recompile(graph, nodes=nodes)
    assert code in {diagnostic.code for diagnostic in invalid.diagnostics}


def test_missing_external_heat_input_and_instantaneous_feedback_are_rejected():
    graph = room_temperature_graph()
    invalid = _recompile(
        graph, external_inputs=frozenset({"sample_environment.ambient_temperature"})
    )
    assert "mechanism.required_input_missing" in {item.code for item in invalid.diagnostics}
    edges = tuple(
        replace(edge, delayed=False, delay_windows=0, state_owner=None) for edge in graph.edges
    )
    invalid = _recompile(graph, edges=edges)
    assert "mechanism.instantaneous_cycle" in {item.code for item in invalid.diagnostics}


@pytest.mark.static_check
def test_generator_check_is_current_without_native_imports():
    before = HEADER.read_bytes()
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools/maintenance/generate_reference_physics.py"), "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert HEADER.read_bytes() == before


def test_generator_check_detects_stale_bytes_without_rewriting(tmp_path, monkeypatch, capsys):
    output = tmp_path / "reference.h"
    monkeypatch.setattr(generate_reference_physics, "OUTPUT_PATH", output)
    monkeypatch.setattr(generate_reference_physics, "REPO_ROOT", tmp_path)
    assert generate_reference_physics.main([]) == 0
    current = output.read_bytes()
    assert generate_reference_physics.main(["--check"]) == 0
    output.write_bytes(current.replace(b"500.0", b"501.0", 1))
    stale = output.read_bytes()
    assert stale != current
    assert generate_reference_physics.main(["--check"]) == 1
    assert output.read_bytes() == stale
    capsys.readouterr()


def _qualification_owner_snapshots(graph):
    # Deliberately synthetic shape tests. The binding test separately consumes
    # the real native catalog; these values never claim runtime evidence.
    systems = DRAG_NATIVE_STAGE_BINDINGS if graph.graph_id == DRAG_GRAPH_ID else ROOM_NATIVE_STAGE_BINDINGS
    stages = {
        "EFReferenceSampleEnvironment": "reference.sample_environment.v1",
        "EFReferenceThermalFlow": "reference.thermal_flow.v1",
        "EFReferenceThermalIntegrate": "reference.thermal_integrate.v1",
        "EFReferenceMotionForce": "reference.motion_force.v1",
        "EFReferenceMotionIntegrate": "reference.motion_integrate.v1",
        "EFReferencePublish": "reference.publish.v1",
    }
    feedback = ["reference.thermal.state", "reference.motion.state"]
    reads = {
        "sample_environment": [*feedback, "environment", "transform"],
        "wall_heat_flow": [feedback[0], "reference.workspace.sample"],
        "thermal_integrate": [feedback[0], "reference.workspace.thermal_flow"],
        "linear_drag_force": [feedback[1], "reference.workspace.sample"],
        "motion_integrate": [feedback[1], "reference.workspace.motion_force"],
        "publish": [*feedback, "reference.workspace.thermal_candidate", "reference.workspace.motion_candidate"],
    }
    latency = {
        "sample_environment": "after_post_update_and_workspace_reset",
        "thermal_integrate": "explicit_euler_candidate_only",
        "motion_integrate": "semi_implicit_euler_candidate_only",
        "publish": "after_all_reference_candidates_validate",
    }
    sample = stages["EFReferenceSampleEnvironment"]
    publish = stages["EFReferencePublish"]
    connections = {sample: [], publish: []}
    for name in ("Thermal", "Motion"):
        middle = stages["EFReference" + name + ("Flow" if name == "Thermal" else "Force")]
        last = stages["EFReference" + name + "Integrate"]
        connections[sample].append(sample + "->" + middle)
        connections[middle] = [middle + "->" + last]
        connections[last] = [last + "->" + publish]
        connections[publish].extend(connections[last])
    barriers = {"publish": ["all_reference_candidates_validated", "stage_publish"],
                "sample_environment": ["reference_step_reset"]}
    return {
        stages[systems[node_id]]: {
            "node_id": stages[systems[node_id]],
            "semantic_stage": [stages[systems[node_id]]],
            "owner_module": "src/systems/physics/reference_physics_systems.cpp",
            "input_packets": sorted({port.schema for port in spec.inputs}),
            "output_packets": sorted({port.schema for port in spec.outputs}),
            "read_state_shards": reads[node_id],
            "write_state_shards": ["reference.thermal.state", "reference.motion.state", "transform", "velocity"]
            if node_id == "publish" else [],
            "read_snapshot_policy": "committed" if node_id == "sample_environment" else "same_window",
            "write_commit_policy": "stage_publish" if node_id == "publish" else "scratch_only",
            "clock_domain": "reference_fixed_step_seconds",
            "latency_policy": "same_window_" + latency.get(node_id, "after_environment_sample"),
            "sync_policy": "serial_native_phase_dependency",
            "allowed_same_window_edges": connections[stages[systems[node_id]]],
            "required_barriers": ["native_fixed_step", *barriers.get(node_id, [])],
            "event_families_emitted": [],
            "diagnostic_trace_obligations": ["failed", "failed_entity_id", "reason"]
            + (["publication_index"] if node_id == "publish" else []),
            "facade_visibility": "internal",
            "adapter_projection_allowed": False,
        }
        for node_id, spec in graph.nodes
    }


@pytest.mark.parametrize("factory", (room_temperature_graph, linear_drag_graph))
def test_reference_owner_projection_uses_existing_strict_qualification(factory):
    graph = factory()
    snapshots = _qualification_owner_snapshots(graph)
    systems = DRAG_NATIVE_STAGE_BINDINGS if graph.graph_id == DRAG_GRAPH_ID else ROOM_NATIVE_STAGE_BINDINGS
    order = tuple("::" + system for system in systems.values())
    projected = project_reference_physics_qualification(graph, snapshots, pipeline_order=order)
    assert projected.qualification_only and not projected.executable
    assert projected.graph_identity_digest == graph.identity_digest
    assert len(projected.node_contracts) == 4
    assert all("native_system" not in item.owner_contract for item in projected.node_contracts)
    with pytest.raises(MechanismGraphError, match="native_stage_manifest_missing"):
        project_reference_physics_qualification(graph, {})
    with pytest.raises(MechanismGraphError, match="realized_order_mismatch"):
        project_reference_physics_qualification(graph, snapshots, pipeline_order=tuple(reversed(order)))
    with pytest.raises(MechanismGraphError, match="realized_order_unresolved"):
        project_reference_physics_qualification(graph, snapshots, pipeline_order=order[:-1])
    next(iter(snapshots.values()))["diagnostic_trace_obligations"].append("new_owner_fact")
    with pytest.raises(MechanismGraphError, match="native_stage_manifest_stale"):
        project_reference_physics_qualification(
            graph, snapshots, expected_manifest_registry_digest=projected.manifest_registry_digest
        )


@pytest.mark.parametrize("mutation,match", [
    ("owner", "native_stage_owner_mismatch"),
    ("packet", "native_stage_packet_mismatch"),
    ("scratch_writer", "native_stage_write_shard_conflict"),
    ("publisher", "native_stage_publication_mismatch"),
    ("clock", "native_stage_clock_mismatch"),
    ("snapshot", "native_stage_snapshot_mismatch"),
    ("commit", "native_stage_publication_mismatch"),
    ("projection", "native_stage_projection_mismatch"),
])
def test_reference_owner_projection_rejects_wrong_owner_packets_and_publication(mutation, match):
    graph = room_temperature_graph()
    snapshots = _qualification_owner_snapshots(graph)
    sample = snapshots["reference.sample_environment.v1"]
    if mutation == "owner":
        sample["owner_module"] = "other.owner"
    elif mutation == "packet":
        sample["output_packets"] = ["WrongPacket.v1"]
    elif mutation == "scratch_writer":
        sample["write_state_shards"] = ["reference.thermal.state"]
    elif mutation == "clock":
        sample["clock_domain"] = "caller_chosen_clock"
    elif mutation == "snapshot":
        sample["read_snapshot_policy"] = "same_window"
    elif mutation == "commit":
        sample["write_commit_policy"] = "stage_publish"
    elif mutation == "projection":
        sample["adapter_projection_allowed"] = True
    else:
        snapshots["reference.publish.v1"]["write_state_shards"] = []
    with pytest.raises(MechanismGraphError, match=match):
        project_reference_physics_qualification(graph, snapshots)


def test_heated_room_projection_identifies_only_the_exact_lowered_child():
    child = room_temperature_graph()
    snapshots = _qualification_owner_snapshots(child)
    projected = project_reference_physics_qualification(heated_room_graph(), snapshots)
    assert projected.graph_identity_digest == child.identity_digest
    assert len(projected.node_contracts) == 4
    assert "heater_source" not in {item.node_id for item in projected.node_contracts}
    changed = _recompile(child, nodes={
        node: replace(spec, parameters={"conductance_w_per_k": 501.0})
        if node == "wall_heat_flow" else spec for node, spec in child.nodes
    })
    with pytest.raises(MechanismGraphError, match="closed owner graph"):
        project_reference_physics_qualification(changed, snapshots)


@pytest.mark.parametrize(("stage", "field", "replacement", "reason"), [
    ("sample_environment", "required_barriers", ["native_fixed_step"], "barrier_mismatch"),
    ("thermal_flow", "read_state_shards", ["reference.motion.state", "reference.workspace.sample"], "dependency_mismatch"),
    ("thermal_integrate", "latency_policy", "same_window_semi_implicit_euler_candidate_only", "barrier_mismatch"),
    ("thermal_integrate", "allowed_same_window_edges", ["reference.publish.v1->reference.thermal_integrate.v1"],
     "dependency_mismatch"),
    ("publish", "read_state_shards", ["reference.thermal.state"], "dependency_mismatch"),
    ("publish", "required_barriers", ["stage_publish", "native_fixed_step"], "barrier_mismatch"),
    ("publish", "diagnostic_trace_obligations", ["failed", "failed_entity_id", "reason"], "failure_evidence_missing"),
])
def test_reference_projection_rejects_incompatible_authority_even_with_fresh_digest(stage, field, replacement, reason):
    graph = room_temperature_graph()
    snapshots = _qualification_owner_snapshots(graph)
    snapshots[f"reference.{stage}.v1"][field] = replacement
    with pytest.raises(MechanismGraphError, match=reason):
        project_reference_physics_qualification(graph, snapshots)
