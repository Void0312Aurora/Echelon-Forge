"""Bounded, non-executing reference-physics authoring contracts for RFC #458.

These descriptors and their generated identities do not grant native admission.
The native owner must verify the closed package and lower its known stages into
the existing execution path. There is no Python physics interpreter here.

The frozen v1 identities mark every ``per_second`` node ``stateful``. That
historical workspace annotation is preserved byte-for-byte, not inferred from
cadence by the compiler. For sampling, algebra and the heater source it means
entity-local step workspace, not a fabricated persistent state shard. Only
``publish`` owns the committed entity state. Explicit one-window edges read its previous snapshot;
``thermal_integrate.initial_temperature_k`` initializes that snapshot, while
the drag initial position/velocity belong to spawn placement.
"""

from __future__ import annotations

import hashlib
from types import MappingProxyType
from typing import Any, Mapping

from python.composition.identity import encode_codepoint_finite_json_bytes
from python.mechanisms.ports import (
    CompiledMechanismGraph,
    GraphEdge,
    MechanismGraphError,
    MechanismSpec,
    PortSpec,
    StageManifestQualificationProjection,
    _identity_payload,
    _manifest_contract_payload,
    compile_mechanism_graph,
    compose_graph_as_mechanism,
    project_stage_manifest_qualification,
    validate_realized_order,
)

BACKEND_REF = "cpu_exact.reference"
ROOM_GRAPH_ID = "reference_physics.room_temperature.v1"
DRAG_GRAPH_ID = "reference_physics.linear_drag.v1"
HEATED_ROOM_GRAPH_ID = "reference_physics.heated_room.v1"
ROOM_COMPOSITE_ID = "reference_physics.RoomComposite"

# These mappings are the exact boundaries consumed by compose_graph_as_mechanism.
# Its existing composite identity includes the child hash and all these bindings.
ROOM_INPUT_BINDINGS = MappingProxyType(
    {
        "ambient_temperature": "sample_environment.ambient_temperature",
        "heater_power": "thermal_integrate.heater_power",
    }
)
ROOM_OUTPUT_BINDINGS = MappingProxyType({"temperature": "publish.temperature"})
ROOM_NATIVE_STAGE_BINDINGS = MappingProxyType(
    {
        "sample_environment": "EFReferenceSampleEnvironment",
        "wall_heat_flow": "EFReferenceThermalFlow",
        "thermal_integrate": "EFReferenceThermalIntegrate",
        "publish": "EFReferencePublish",
    }
)
DRAG_NATIVE_STAGE_BINDINGS = MappingProxyType(
    {
        "sample_environment": "EFReferenceSampleEnvironment",
        "linear_drag_force": "EFReferenceMotionForce",
        "motion_integrate": "EFReferenceMotionIntegrate",
        "publish": "EFReferencePublish",
    }
)
_SCHEMAS = frozenset({"Temperature.v1", "HeatFlow.v1", "Position3.v1", "Velocity3.v1", "Force3.v1"})


def _port(
    name: str,
    schema: str,
    unit: str,
    *,
    frame: str = "scalar",
    freshness: str = "per_step",
) -> PortSpec:
    return PortSpec(name, schema, unit, frame, visibility="truth", freshness=freshness)


def _policy(*, parameter_units: Mapping[str, str] | None = None, **declarations: Any) -> dict:
    return {
        "numerical_rate": "per_second",
        "time_unit": "second",
        "dt_source": "world_time_step",
        "sampling_epoch": "reference_package_step_start_after_post_update",
        "state_scope": "stage_scratch",
        "persistent_state_shards": [],
        "parameter_units": dict(parameter_units or {}),
        **declarations,
    }


def _node(
    name: str,
    *,
    inputs: tuple[PortSpec, ...] = (),
    outputs: tuple[PortSpec, ...] = (),
    parameters: Mapping[str, Any] | None = None,
    policy: Mapping[str, Any] | None = None,
    delay_windows: int = 0,
) -> MechanismSpec:
    return MechanismSpec(
        mechanism_id=f"reference_physics.{name}",
        version="1",
        inputs=inputs,
        outputs=outputs,
        stateful=True,
        clock="per_second",
        delay_windows=delay_windows,
        implementation_ref=f"reference_physics::{name}",
        parameters=parameters or {},
        backend_ref=BACKEND_REF,
        clock_policy=policy or _policy(),
    )


def room_temperature_graph() -> CompiledMechanismGraph:
    """Describe an explicit ambient/heat input and one entity's heat balance.

    Q_wall = conductance * (ambient - previous_published_temperature), and
    T_next = T_previous + dt_seconds * (Q_wall + heater_power) / heat_capacity.
    Even an unheated room supplies the explicit external heater input as 0 W;
    it is not an overrideable parameter or an implicitly missing producer.
    """
    temperature = lambda name, **kw: _port(name, "Temperature.v1", "kelvin", **kw)
    heat = lambda name: _port(name, "HeatFlow.v1", "watt")
    return compile_mechanism_graph(
        ROOM_GRAPH_ID,
        {
            "sample_environment": _node(
                "sample_temperature",
                inputs=(temperature("ambient_temperature"),),
                outputs=(temperature("ambient_temperature"),),
                policy=_policy(
                    environment_owner="IEnvironmentModel::get_atmosphere_at",
                    environment_field="AtmosphericData.temperature",
                    sample_at="entity_position_local_enu",
                    freshness="per_step",
                ),
            ),
            "wall_heat_flow": _node(
                "wall_heat_flow",
                inputs=(
                    temperature("ambient_temperature"),
                    temperature("temperature", freshness="published"),
                ),
                outputs=(heat("heat_flow"),),
                parameters={"conductance_w_per_k": 500.0},
                policy=_policy(parameter_units={"conductance_w_per_k": "watt_per_kelvin"}),
            ),
            "thermal_integrate": _node(
                "thermal_integrate",
                inputs=(
                    heat("wall_heat_flow"),
                    heat("heater_power"),
                    temperature("previous_temperature", freshness="published"),
                ),
                outputs=(temperature("temperature"),),
                parameters={
                    "thermal_capacity_j_per_k": 120000.0,
                    "initial_temperature_k": 285.15,
                },
                policy=_policy(
                    parameter_units={
                        "thermal_capacity_j_per_k": "joule_per_kelvin",
                        "initial_temperature_k": "kelvin",
                    },
                    state_initializer={
                        "publish.temperature": "thermal_integrate.initial_temperature_k"
                    },
                    integration="explicit_euler_seconds",
                    reads="previous_published_snapshot",
                ),
            ),
            "publish": _node(
                "publish_temperature",
                inputs=(temperature("temperature"),),
                outputs=(temperature("temperature", freshness="published"),),
                delay_windows=1,
                policy=_policy(
                    state_scope="entity_published",
                    persistent_state_shards=["temperature"],
                    state_initializer="thermal_integrate.initial_temperature_k",
                    publication="window_commit_after_all_candidates_validate",
                    failure="retain_previous_published_snapshot",
                ),
            ),
        },
        (
            GraphEdge(
                "sample_environment", "ambient_temperature", "wall_heat_flow", "ambient_temperature"
            ),
            GraphEdge("wall_heat_flow", "heat_flow", "thermal_integrate", "wall_heat_flow"),
            GraphEdge("thermal_integrate", "temperature", "publish", "temperature"),
            GraphEdge(
                "publish", "temperature", "wall_heat_flow", "temperature", True, 1, "publish"
            ),
            GraphEdge(
                "publish",
                "temperature",
                "thermal_integrate",
                "previous_temperature",
                True,
                1,
                "publish",
            ),
        ),
        external_inputs=frozenset(ROOM_INPUT_BINDINGS.values()),
        known_schemas=_SCHEMAS,
    )


def linear_drag_graph() -> CompiledMechanismGraph:
    """Describe ENU linear drag with wind sampled freshly through the environment.

    F = -drag_coefficient * (previous_velocity - wind),
    v_next = v_previous + dt_seconds * F / mass, and
    x_next = x_previous + dt_seconds * v_next (semi-implicit Euler).
    Spawn placement, not mechanism overrides, initializes position and velocity.
    """

    def velocity(name: str, **kw: Any) -> PortSpec:
        return _port(name, "Velocity3.v1", "meter_per_second", frame="local_enu", **kw)

    def position(name: str, **kw: Any) -> PortSpec:
        return _port(name, "Position3.v1", "meter", frame="local_enu", **kw)

    force = lambda name: _port(name, "Force3.v1", "newton", frame="local_enu")
    return compile_mechanism_graph(
        DRAG_GRAPH_ID,
        {
            "sample_environment": _node(
                "sample_wind",
                inputs=(velocity("wind"),),
                outputs=(velocity("wind"),),
                policy=_policy(
                    environment_owner="IEnvironmentModel::get_atmosphere_at",
                    environment_field="AtmosphericData.wind_velocity",
                    sample_at="entity_position_local_enu",
                    freshness="per_step",
                ),
            ),
            "linear_drag_force": _node(
                "linear_drag_force",
                inputs=(velocity("wind"), velocity("velocity", freshness="published")),
                outputs=(force("force"),),
                parameters={"drag_coefficient_kg_per_s": 2.0},
                policy=_policy(
                    parameter_units={"drag_coefficient_kg_per_s": "kilogram_per_second"}
                ),
            ),
            "motion_integrate": _node(
                "motion_integrate",
                inputs=(
                    force("force"),
                    position("previous_position", freshness="published"),
                    velocity("previous_velocity", freshness="published"),
                ),
                outputs=(position("position"), velocity("velocity")),
                parameters={"mass_kg": 10.0},
                policy=_policy(
                    parameter_units={"mass_kg": "kilogram"},
                    integration="semi_implicit_euler_seconds",
                    reads="previous_published_snapshot",
                    state_initializer="spawn_placement.position_and_velocity",
                ),
            ),
            "publish": _node(
                "publish_motion",
                inputs=(position("position"), velocity("velocity")),
                outputs=(
                    position("position", freshness="published"),
                    velocity("velocity", freshness="published"),
                ),
                delay_windows=1,
                policy=_policy(
                    state_scope="entity_published",
                    persistent_state_shards=["position", "velocity"],
                    state_initializer="spawn_placement.position_and_velocity",
                    publication="window_commit_after_all_candidates_validate",
                    failure="retain_previous_published_snapshot",
                ),
            ),
        },
        (
            GraphEdge("sample_environment", "wind", "linear_drag_force", "wind"),
            GraphEdge("linear_drag_force", "force", "motion_integrate", "force"),
            GraphEdge("motion_integrate", "position", "publish", "position"),
            GraphEdge("motion_integrate", "velocity", "publish", "velocity"),
            GraphEdge("publish", "velocity", "linear_drag_force", "velocity", True, 1, "publish"),
            GraphEdge(
                "publish", "position", "motion_integrate", "previous_position", True, 1, "publish"
            ),
            GraphEdge(
                "publish", "velocity", "motion_integrate", "previous_velocity", True, 1, "publish"
            ),
        ),
        external_inputs=frozenset({"sample_environment.wind"}),
        known_schemas=_SCHEMAS,
    )


def _room_composite() -> MechanismSpec:
    return compose_graph_as_mechanism(
        room_temperature_graph(),
        mechanism_id=ROOM_COMPOSITE_ID,
        version="1",
        inputs=(
            _port("ambient_temperature", "Temperature.v1", "kelvin"),
            _port("heater_power", "HeatFlow.v1", "watt"),
        ),
        outputs=(_port("temperature", "Temperature.v1", "kelvin", freshness="published"),),
        input_bindings=ROOM_INPUT_BINDINGS,
        output_bindings=ROOM_OUTPUT_BINDINGS,
    )


def heated_room_graph() -> CompiledMechanismGraph:
    """Recursively bind a pure 100 W stage parameter to the closed room child.

    The composite has no parent parameter bag; child defaults are fixed by the
    child graph digest. Native lowering can statically flatten this exact package
    to the room stages and one workspace/state. The heater adds no state shard
    and no interpreter, and only its ``power_w`` is a parent binding override.
    """
    return compile_mechanism_graph(
        HEATED_ROOM_GRAPH_ID,
        {
            "heater_source": _node(
                "heater_source",
                outputs=(_port("heater_power", "HeatFlow.v1", "watt"),),
                parameters={"power_w": 100.0},
                policy=_policy(
                    parameter_units={"power_w": "watt"},
                    value_source="immutable_stage_parameter",
                    numerical_integration="none",
                ),
            ),
            "room": _room_composite(),
        },
        (GraphEdge("heater_source", "heater_power", "room", "heater_power"),),
        external_inputs=frozenset({"room.ambient_temperature"}),
        known_schemas=_SCHEMAS,
    )


def graph_identity_payload(graph: CompiledMechanismGraph) -> dict[str, Any]:
    """Return a detached compiler identity payload, not diagnostics/as_dict JSON.

    Reuse the compiler's single identity definition and independently check its
    bytes against the compiled digest. This bounded helper does not establish a
    second canonicalization or accept graph data as native execution authority.
    """
    if not graph.valid:
        raise MechanismGraphError("reference physics identity requires a valid graph")
    if graph.schema_vocabulary_ref is not None or graph.freshness_vocabulary_ref is not None:
        raise MechanismGraphError("reference physics graphs have no external vocabulary identity")
    payload = _identity_payload(
        graph.graph_id, dict(graph.nodes), graph.edges, external_inputs=graph.external_inputs
    )
    encoded = encode_codepoint_finite_json_bytes(payload)
    if hashlib.sha256(encoded).hexdigest() != graph.identity_digest:
        raise MechanismGraphError("reference physics compiler identity mismatch")
    return payload


def graph_identity_json(graph: CompiledMechanismGraph) -> str:
    """Serialize the existing compiler payload as exact sorted UTF-8 JSON bytes."""
    return encode_codepoint_finite_json_bytes(graph_identity_payload(graph)).decode("utf-8")


# Semantic requirements of the closed reference graphs, not a catalog or an
# alternative registration order. Persistent state belongs to the one joint
# publisher. Scratch dependencies name the actual candidates read this step.
_FEEDBACK = frozenset({"reference.thermal.state", "reference.motion.state"})
_REFERENCE_READS = MappingProxyType({
    "sample_environment": _FEEDBACK | {"environment", "transform"},
    "wall_heat_flow": frozenset({"reference.thermal.state", "reference.workspace.sample"}),
    "thermal_integrate": frozenset({"reference.thermal.state", "reference.workspace.thermal_flow"}),
    "linear_drag_force": frozenset({"reference.motion.state", "reference.workspace.sample"}),
    "motion_integrate": frozenset({"reference.motion.state", "reference.workspace.motion_force"}),
    "publish": _FEEDBACK | {"reference.workspace.thermal_candidate", "reference.workspace.motion_candidate"},
})


def _require_reference_storage_path(node, manifest, bindings, edges):
    stage = bindings[node]

    def facts(key):
        values = manifest.get(key)
        if (not isinstance(values, (tuple, list)) or any(type(value) is not str for value in values)
                or len(values) != len(set(values))):
            raise MechanismGraphError(f"mechanism.native_stage_invalid_selection: {stage}.{key}")
        return set(values)

    if facts("semantic_stage") != {stage} or facts("read_state_shards") != _REFERENCE_READS[node]:
        raise MechanismGraphError(f"mechanism.native_stage_dependency_mismatch: {stage}")
    barriers = {"native_fixed_step"}
    traces = {"failed", "failed_entity_id", "reason"}
    if node == "sample_environment":
        barriers.add("reference_step_reset")
        latency = "same_window_after_post_update_and_workspace_reset"
    elif node == "publish":
        barriers.update(("all_reference_candidates_validated", "stage_publish"))
        traces.add("publication_index")
        latency = "same_window_after_all_reference_candidates_validate"
    elif node == "thermal_integrate":
        latency = "same_window_explicit_euler_candidate_only"
    elif node == "motion_integrate":
        latency = "same_window_semi_implicit_euler_candidate_only"
    else:
        latency = "same_window_after_environment_sample"
    if facts("required_barriers") != barriers or manifest.get("latency_policy") != latency:
        raise MechanismGraphError(f"mechanism.native_stage_barrier_mismatch: {stage}")
    if not traces <= facts("diagnostic_trace_obligations"):
        raise MechanismGraphError(f"mechanism.native_stage_failure_evidence_missing: {stage}")
    # The shared sampler and final publisher also declare the sibling graph's
    # edge. Other stages require only their own outgoing path. Feedback is delayed
    # by the publisher and can never license a reverse same-window connection.
    expected = {f"{bindings[e.source_node]}->{bindings[e.target_node]}" for e in edges
                if not e.delayed and (e.source_node == node or (node == "publish" and e.target_node == node))}
    allowed = facts("allowed_same_window_edges")
    if node == "sample_environment":
        expected.update(f"{stage}->reference.{branch}.v1" for branch in ("thermal_flow", "motion_force"))
    if node == "publish":
        expected.update(f"reference.{branch}.v1->{stage}" for branch in ("thermal_integrate", "motion_integrate"))
    if allowed != expected:
        raise MechanismGraphError(f"mechanism.native_stage_dependency_mismatch: {stage}.allowed_same_window_edges")


def project_reference_physics_qualification(
    graph: CompiledMechanismGraph,
    stage_manifests: Mapping[str, Any],
    *,
    pipeline_order: tuple[str, ...] = (),
    expected_manifest_registry_digest: str | None = None,
) -> StageManifestQualificationProjection:
    """Qualify only the pinned reference package against native owner snapshots.

    This reuses the existing non-executing projector; it installs nothing and
    grants no entity admission. Heated-room constant-folds its heater into the
    exact room child, so its result explicitly identifies that child, not a
    fabricated seventh native system or a parent execution projection. Graph
    identity and parent/child boundary checks remain the existing compiler's.
    Native DTOs have no system-name field: realized order uses the separately
    owner-pinned mapping above, never a guessed owner-module path.
    """
    factories = {
        ROOM_GRAPH_ID: room_temperature_graph,
        DRAG_GRAPH_ID: linear_drag_graph,
        HEATED_ROOM_GRAPH_ID: heated_room_graph,
    }
    factory = factories.get(graph.graph_id)
    if factory is None or graph_identity_json(graph) != graph_identity_json(factory()):
        raise MechanismGraphError("reference physics qualification requires the closed owner graph")
    if graph.graph_id == HEATED_ROOM_GRAPH_ID:
        graph = room_temperature_graph()
    native_systems = (
        DRAG_NATIVE_STAGE_BINDINGS if graph.graph_id == DRAG_GRAPH_ID else ROOM_NATIVE_STAGE_BINDINGS
    )
    stage_ids = {
        "EFReferenceSampleEnvironment": "reference.sample_environment.v1",
        "EFReferenceThermalFlow": "reference.thermal_flow.v1",
        "EFReferenceThermalIntegrate": "reference.thermal_integrate.v1",
        "EFReferenceMotionForce": "reference.motion_force.v1",
        "EFReferenceMotionIntegrate": "reference.motion_integrate.v1",
        "EFReferencePublish": "reference.publish.v1",
    }
    bindings = {node: stage_ids[system] for node, system in native_systems.items()}
    # Detach once, before owner-specific checks. Both these checks and the
    # common qualification digest must observe the same values.
    stage_manifests = {stage: _manifest_contract_payload(item) for stage in bindings.values()
                       if (item := stage_manifests.get(stage)) is not None}
    for node_id, spec in graph.nodes:
        stage_id = bindings[node_id]
        manifest = stage_manifests.get(stage_id)
        if manifest is None:
            continue  # The strict shared projector reports a missing owner.

        owner_field = manifest.get

        if owner_field("owner_module") != "src/systems/physics/reference_physics_systems.cpp":
            raise MechanismGraphError(f"mechanism.native_stage_owner_mismatch: {stage_id}")
        if owner_field("clock_domain") != "reference_fixed_step_seconds":
            raise MechanismGraphError(f"mechanism.native_stage_clock_mismatch: {stage_id}")
        expected_snapshot = "committed" if node_id == "sample_environment" else "same_window"
        if (owner_field("read_snapshot_policy") != expected_snapshot
                or owner_field("sync_policy") != "serial_native_phase_dependency"):
            raise MechanismGraphError(f"mechanism.native_stage_snapshot_mismatch: {stage_id}")
        if (owner_field("facade_visibility") != "internal"
                or owner_field("adapter_projection_allowed") is not False):
            raise MechanismGraphError(f"mechanism.native_stage_projection_mismatch: {stage_id}")
        expected_commit = "stage_publish" if node_id == "publish" else "scratch_only"
        if owner_field("write_commit_policy") != expected_commit:
            raise MechanismGraphError(f"mechanism.native_stage_publication_mismatch: {stage_id}")
        for ports, field in ((spec.inputs, "input_packets"), (spec.outputs, "output_packets")):
            packets = owner_field(field)
            if not isinstance(packets, (list, tuple)) or not {port.schema for port in ports} <= set(packets):
                raise MechanismGraphError(f"mechanism.native_stage_packet_mismatch: {stage_id}.{field}")
        writes = owner_field("write_state_shards")
        if node_id != "publish" and writes:
            raise MechanismGraphError(f"mechanism.native_stage_write_shard_conflict: {stage_id}")
        if node_id == "publish" and set(writes or ()) != {
            "reference.thermal.state", "reference.motion.state", "transform", "velocity"
        }:
            raise MechanismGraphError(f"mechanism.native_stage_publication_mismatch: {stage_id}")
        _require_reference_storage_path(node_id, manifest, bindings, graph.edges)
    projection = project_stage_manifest_qualification(
        graph,
        node_stage_bindings=bindings,
        stage_manifests=stage_manifests,
        expected_manifest_registry_digest=expected_manifest_registry_digest,
    )
    if pipeline_order:
        normalized_order = tuple(name.removeprefix("::") for name in pipeline_order)
        if any(normalized_order.count(system) != 1 for system in native_systems.values()):
            raise MechanismGraphError("mechanism.realized_order_unresolved: reference node missing or duplicated")
        diagnostics = validate_realized_order(
            graph, node_systems=native_systems, pipeline_order=normalized_order
        )
        if diagnostics:
            raise MechanismGraphError("mechanism.realized_order_mismatch: reference stage dependency")
    return projection
