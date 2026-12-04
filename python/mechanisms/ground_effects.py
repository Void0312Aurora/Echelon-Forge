"""Static Ground consumer of the shared native effects and observation owners.

The Ground target uses the maintained structured effects route. These
descriptors qualify its DamageReport publication boundary; they do not bind
GroundDamageStateUpdate or GroundInfantryMovement, which have no native stage
manifests, or install any authored graph in the runtime.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Any, Mapping

from python.mechanisms.air_perception import AIR_PERCEPTION_OWNER_SCHEMA_VOCABULARY
from python.mechanisms.ports import (
    CompiledMechanismGraph,
    GraphEdge,
    MechanismGraphError,
    MechanismSchemaVocabulary,
    MechanismSchemaVocabularyRegistry,
    MechanismSpec,
    PortSpec,
    SchemaVocabulary,
    SchemaVocabularyEntry,
    StageManifestQualificationProjection,
    compile_mechanism_graph,
    project_stage_manifest_qualification,
)

EFFECTS_OWNER = "src/core/engine/simulation_kernel_damage_debug_api.cpp"
OBSERVATION_OWNER = "src/runtime/facade/runtime_facade.cpp"
GROUND_EFFECTS_STAGE_BINDINGS = MappingProxyType(
    {"effects": "effects_damage.v1", "observation": "observation_export.v1"}
)
GROUND_EFFECTS_OWNER_SCHEMA_VOCABULARY = MechanismSchemaVocabulary(
    vocabulary_id="qualification.ground.effects.schemas",
    version="1",
    entries=(
        SchemaVocabularyEntry("EffectsEvent", EFFECTS_OWNER),
        SchemaVocabularyEntry("MunitionLifecyclePacket", EFFECTS_OWNER),
        SchemaVocabularyEntry("DamageReport", EFFECTS_OWNER),
        SchemaVocabularyEntry("ObservationBatchPacket", OBSERVATION_OWNER),
    ),
)
AIR_GROUND_SCHEMA_REGISTRY = MechanismSchemaVocabularyRegistry(
    registry_id="qualification.air_ground.schemas",
    version="1",
    vocabularies=(
        AIR_PERCEPTION_OWNER_SCHEMA_VOCABULARY,
        GROUND_EFFECTS_OWNER_SCHEMA_VOCABULARY,
    ),
)


def ground_effects_qualification_graph(
    *, schema_vocabulary: SchemaVocabulary = AIR_GROUND_SCHEMA_REGISTRY,
) -> CompiledMechanismGraph:
    """Compile the Ground effects-to-observation boundary without execution.

    Packet labels are the native owner's existing names, including their
    compound fields. A packet has no single physical unit or frame; numerical
    field semantics remain with the native packet/effects owners. The window
    clock describes publication, not a new damage integration cadence.
    """
    return compile_mechanism_graph(
        "qualification.ground.effects_to_observation",
        {
            "effects": MechanismSpec(
                "ground.shared_effects_damage",
                "1",
                inputs=(
                    PortSpec("event", "EffectsEvent", visibility="effect"),
                    PortSpec("munition", "MunitionLifecyclePacket", visibility="truth"),
                ),
                outputs=(PortSpec("report", "DamageReport", visibility="effect"),),
                stateful=True,
                implementation_ref=EFFECTS_OWNER,
            ),
            "observation": MechanismSpec(
                "ground.shared_observation_export",
                "1",
                inputs=(PortSpec("damage", "DamageReport", visibility="effect"),),
                outputs=(
                    PortSpec("packet", "ObservationBatchPacket", visibility="agent_observation"),
                ),
                implementation_ref=OBSERVATION_OWNER,
            ),
        },
        (GraphEdge("effects", "report", "observation", "damage"),),
        external_inputs=frozenset({"effects.event", "effects.munition"}),
        schema_vocabulary=schema_vocabulary,
    )


def project_ground_effects_qualification(
    stage_manifests: Mapping[str, Any],
    *,
    expected_manifest_registry_digest: str | None = None,
    schema_vocabulary: SchemaVocabulary = AIR_GROUND_SCHEMA_REGISTRY,
) -> StageManifestQualificationProjection:
    """Bind to actual shared-owner snapshots, never to inferred Ground stages.

    Check the measured owner and packet correspondence as well as the generic
    strict manifest contract. This does not claim full packet input closure or
    realized Flecs order for the native owner modules.
    """
    graph = ground_effects_qualification_graph(schema_vocabulary=schema_vocabulary)
    for node_id, spec in graph.nodes:
        stage_id = GROUND_EFFECTS_STAGE_BINDINGS[node_id]
        manifest = stage_manifests.get(stage_id)
        if manifest is None:
            continue  # The generic projector reports the missing native owner.

        def owner_field(name: str) -> Any:
            if isinstance(manifest, Mapping):
                return manifest.get(name)
            return getattr(manifest, name, None)

        if owner_field("owner_module") != spec.implementation_ref:
            raise MechanismGraphError(
                f"mechanism.native_stage_owner_mismatch: {stage_id} does not own {node_id}"
            )
        for ports, field in ((spec.inputs, "input_packets"), (spec.outputs, "output_packets")):
            packets = owner_field(field)
            if not isinstance(packets, (list, tuple)) or not {
                port.schema for port in ports
            } <= set(packets):
                raise MechanismGraphError(
                    f"mechanism.native_stage_packet_mismatch: {stage_id}.{field}"
                )
    return project_stage_manifest_qualification(
        graph,
        node_stage_bindings=GROUND_EFFECTS_STAGE_BINDINGS,
        stage_manifests=stage_manifests,
        expected_manifest_registry_digest=expected_manifest_registry_digest,
    )
