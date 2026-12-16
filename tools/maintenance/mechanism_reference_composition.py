#!/usr/bin/env python3
"""Generate the bounded native reference profile without changing the default.

This is a composition artifact producer, not a mechanism execution registry.
Native function mappings remain owned by the engine contribution declarations.
"""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

from python.simulation.composition import manifest as composition
from python.simulation.composition import projection
from python.simulation.composition import profile
from python.simulation.composition import plan as closed_plan
from python.simulation.composition._header_emission import cpp_raw_string_chunks
from python.simulation.composition._native_registry_metadata_generated import REGISTRY_METADATA
from python.simulation.composition.registry_metadata import RegistryMetadata
from tools.maintenance.generate_engine_registration_metadata import checked_registry_metadata


ROOT = Path(__file__).resolve().parents[2]
PROFILE_ID = "builtin.mechanism_reference.v1"
FIXTURES = ROOT / "tests/fixtures/mechanisms"
HEADER = ROOT / "src/runtime/contracts/composition/mechanism_reference_manifest.v1.generated.h"
PLAN_HEADER = ROOT / "src/runtime/contracts/composition/mechanism_reference_execution_plan.v1.generated.h"
# Runtime-specific manifest policy, separately admitted from native metadata.
_REFERENCE_SYSTEM_POLICY = {
    "builtin.system.reference.sample_environment": (
        "reference.sample_environment.v1", "EFReferenceSampleEnvironment",
        ('EnvironmentModelRef', 'Transform', 'ReferenceThermalModel', 'ReferenceThermalState', 'ReferenceThermalWorkspace', 'ReferenceMotionModel', 'ReferenceMotionState', 'ReferenceMotionWorkspace', 'ReferenceFailureState'),
        ('reference.thermal.state', 'reference.motion.state', 'environment'),
        ('reference.workspace',),
        ('simulation.environment.model',), "native_fixed_step",
    ),
    "builtin.system.reference.thermal_flow": (
        "reference.thermal_flow.v1", "EFReferenceThermalFlow",
        ('ReferenceThermalModel', 'ReferenceThermalState', 'ReferenceThermalWorkspace', 'ReferenceFailureState'),
        ('reference.thermal.state', 'reference.workspace'),
        ('reference.workspace',),
        (), "native_fixed_step",
    ),
    "builtin.system.reference.thermal_integrate": (
        "reference.thermal_integrate.v1", "EFReferenceThermalIntegrate",
        ('ReferenceThermalModel', 'ReferenceThermalState', 'ReferenceThermalWorkspace', 'ReferenceFailureState'),
        ('reference.thermal.state', 'reference.workspace'),
        ('reference.workspace',),
        (), "native_fixed_step",
    ),
    "builtin.system.reference.motion_force": (
        "reference.motion_force.v1", "EFReferenceMotionForce",
        ('ReferenceMotionModel', 'ReferenceMotionState', 'ReferenceMotionWorkspace', 'ReferenceFailureState'),
        ('reference.motion.state', 'reference.workspace'),
        ('reference.workspace',),
        (), "native_fixed_step",
    ),
    "builtin.system.reference.motion_integrate": (
        "reference.motion_integrate.v1", "EFReferenceMotionIntegrate",
        ('ReferenceMotionModel', 'ReferenceMotionState', 'ReferenceMotionWorkspace', 'ReferenceFailureState'),
        ('reference.motion.state', 'reference.workspace'),
        ('reference.workspace',),
        (), "native_fixed_step",
    ),
    "builtin.system.reference.publish": (
        "reference.publish.v1", "EFReferencePublish",
        ('ReferenceThermalModel', 'ReferenceThermalState', 'ReferenceThermalWorkspace', 'ReferenceMotionModel', 'ReferenceMotionState', 'ReferenceMotionWorkspace', 'Transform', 'Velocity', 'ReferenceFailureState'),
        ('reference.thermal.state', 'reference.motion.state', 'reference.workspace'),
        ('reference.thermal.state', 'reference.motion.state', 'transform', 'velocity'),
        (), "stage_publish",
    ),
}


def mechanism_reference_manifest(
    *, registry_metadata: RegistryMetadata = REGISTRY_METADATA,
) -> dict:
    manifest = deepcopy(composition.default_compatibility_manifest(registry_metadata=registry_metadata))
    manifest["composition_id"] = PROFILE_ID
    manifest["requested_profile"] = {"profile_id": PROFILE_ID, "profile_version": "1.0.0"}
    manifest["compatibility_claims"] = ["native.bounded_mechanism_reference.v1"]
    for provider in manifest["providers"]:
        if provider["provider_id"] == "builtin.unit_factory.default":
            provider["configuration"] = {"execution_profile": PROFILE_ID}
    manifest["component_contributions"].extend(
        {"component_id": row.component_id, "plugin_id": "builtin.core_runtime",
         "registration_id": row.registration_id}
        for row in registry_metadata.reference_components
    )
    if set(_REFERENCE_SYSTEM_POLICY) != {row.contribution_id for row in registry_metadata.reference_systems}:
        raise ValueError("reference Runtime policy differs from the engine-owned membership")
    for row in registry_metadata.reference_systems:
        contribution = row.contribution_id
        stage, node, components, reads, writes, required_services, barrier = _REFERENCE_SYSTEM_POLICY[contribution]
        manifest["system_contributions"].append({
            "contribution_id": contribution,
            "plugin_id": "builtin.core_runtime",
            "registration_factory_id": row.registration_factory_id,
            "domain": row.domain,
            "required_services": list(required_services),
            "required_components": list(components),
            "provided_components": [],
            "semantic_stage_ids": [stage],
            "executable_node_ids": [node],
            "read_state_shards": list(reads),
            "write_state_shards": list(writes),
            "required_barriers": [barrier],
            "required_capabilities": [],
            "conflicts": [],
            "after": [row.after_contribution_id] if row.after_contribution_id else [],
            "before": [],
        })
        for service in required_services:
            manifest["service_bindings"].append({
                "consumer_kind": "system", "consumer_id": contribution,
                "service_key": service, "provider_id": "builtin.environment.default",
            })
    return manifest


def _pretty(value: dict) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + "\n"


def closed_reference_plan(requested: dict, resolved: dict) -> dict:
    """Compile every owner input through the existing closed-plan authority."""
    request = projection.default_request()
    request["request_id"] = "mechanism_reference.experiment"
    request["requested_profile"] = {"profile_id": PROFILE_ID, "profile_version": "1.0.0"}
    request["intent"]["simulation_id"] = "mechanism_reference.simulation"
    entries = projection.default_entries()
    for entry in entries:
        if entry["category"] == "model":
            entry["descriptor_id"] = "builtin.mechanism_reference.models"
            entry["capabilities"] = ["simulation.model.mechanism_reference"]
        elif entry["category"] == "system":
            entry["descriptor_id"] = "builtin.mechanism_reference.system_graph"
            entry["capabilities"] = ["deterministic.step", "simulation.system.mechanism_reference"]
    lock = projection.build_catalog_lock(request, entries, lock_id="mechanism_reference.admitted_catalog")
    projected = profile.build_profile_projection(request, lock, requested, resolved)
    backend = dict(requested["backend_request"])
    backend["schema_version"] = "echelon_forge.runtime_backend_provider_request.v1"
    backend["provider_implementation_version"] = next(
        row["implementation_version"] for row in requested["providers"]
        if row["provider_id"] == backend["provider_id"]
    )
    plan = closed_plan.build_closed_plan(
        request, lock, projected, backend, requested, resolved,
        plan_id="plan-mechanism-reference-closed",
    )
    closed_plan.validate_closed_plan(plan, request, lock, projected, backend, requested, resolved)
    return plan


def generated_artifacts(*, registry_metadata: RegistryMetadata | None = None) -> dict[Path, str]:
    if registry_metadata is None:
        metadata = checked_registry_metadata()
        if metadata != REGISTRY_METADATA:
            raise ValueError("stale imported engine registration metadata")
    else:
        metadata = registry_metadata
    requested = composition.normalize_manifest(mechanism_reference_manifest(registry_metadata=metadata))
    resolved = composition.resolve_manifest(requested)
    plan = closed_reference_plan(requested, resolved)
    payload = _pretty(resolved)
    chunks = cpp_raw_string_chunks(payload, chunk_size=8000, delimiter="EFJSON", trailing_comma=True)
    rendered = "\n".join(chunks)
    components = [row._asdict() for row in metadata.default_components + metadata.reference_components]
    kernel_systems = [row._asdict() for row in metadata.kernel_systems]
    systems = [row._asdict() for row in metadata.default_systems + metadata.reference_systems]
    graph_sha256 = composition.canonical_sha256({
        "graph_contract_version": "echelon_forge.executable_system_graph.v1",
        "stage_contract_version": resolved["manifest"]["contract_versions"]["stage"],
        "component_contributions": components,
        "kernel_system_contributions": kernel_systems,
        "resolved_system_contributions": systems,
    })
    header = (
        "#pragma once\n\n#include <array>\n#include <string_view>\n\n"
        "// Generated by tools/maintenance/mechanism_reference_composition.py.\n"
        "namespace runtime::composition_contracts::generated {\n\n"
        f"inline constexpr std::array<std::string_view, {len(chunks)}> "
        "kMechanismReferenceResolvedJsonChunks = {\n"
        f"{rendered}\n}};\n\n"
        "inline constexpr std::string_view kMechanismReferenceRequestedSha256 =\n"
        f'    "{resolved["requested_manifest_sha256"]}";\n'
        "inline constexpr std::string_view kMechanismReferenceResolvedSha256 =\n"
        f'    "{resolved["resolved_manifest_sha256"]}";\n\n'
        "inline constexpr std::string_view kMechanismReferenceExecutableGraphSha256 =\n"
        f'    "{graph_sha256}";\n\n'
        "} // namespace runtime::composition_contracts::generated\n"
    )
    return {
        FIXTURES / "mechanism_reference_manifest.requested.json": _pretty(requested),
        FIXTURES / "mechanism_reference_manifest.resolved.json": payload,
        FIXTURES / "mechanism_reference_execution_plan.v1.json":
            composition.canonical_json_bytes(plan).decode("utf-8"),
        PLAN_HEADER: closed_plan.generated_header(plan).replace(
            "kDefaultResolvedExecutionPlanJson", "kMechanismReferenceResolvedExecutionPlanJson"
        ),
        HEADER: header,
    }


if __name__ == "__main__":
    raise SystemExit(
        "Standalone renderer retired. Use python -m tools.maintenance.runtime_composition_artifacts generate or check."
    )
