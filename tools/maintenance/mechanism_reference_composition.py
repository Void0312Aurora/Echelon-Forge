#!/usr/bin/env python3
"""Generate the bounded native reference profile without changing the default.

This is a composition artifact producer, not a mechanism execution registry.
Native function mappings remain in system_contribution_registry.cpp.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path

from tools.maintenance import simulation_composition_contract as composition
from tools.maintenance import runtime_composition_evidence_contract as evidence
from tools.maintenance import runtime_composition_projection_contract as projection
from tools.maintenance import runtime_profile_projection_contract as profile
from tools.maintenance import runtime_resolved_plan_contract as closed_plan


ROOT = Path(__file__).resolve().parents[2]
PROFILE_ID = "builtin.mechanism_reference.v1"
FIXTURES = ROOT / "tests/fixtures/mechanisms"
HEADER = ROOT / "src/runtime/contracts/composition/mechanism_reference_manifest.v1.generated.h"
PLAN_HEADER = ROOT / "src/runtime/contracts/composition/mechanism_reference_execution_plan.v1.generated.h"
COMPONENTS = (
    ("ReferenceThermalModel", "thermal_model"),
    ("ReferenceThermalState", "thermal_state"),
    ("ReferenceThermalWorkspace", "thermal_workspace"),
    ("ReferenceMotionModel", "motion_model"),
    ("ReferenceMotionState", "motion_state"),
    ("ReferenceMotionWorkspace", "motion_workspace"),
    ("ReferenceFailureState", "failure_state"),
)
SYSTEMS = (
    ("sample_environment", "EFReferenceSampleEnvironment",
     ("EnvironmentModelRef", "Transform", "ReferenceThermalModel", "ReferenceThermalState",
      "ReferenceThermalWorkspace", "ReferenceMotionModel", "ReferenceMotionState",
      "ReferenceMotionWorkspace", "ReferenceFailureState"),
     ("reference.thermal.state", "reference.motion.state", "environment"),
     ("reference.workspace",)),
    ("thermal_flow", "EFReferenceThermalFlow",
     ("ReferenceThermalModel", "ReferenceThermalState", "ReferenceThermalWorkspace", "ReferenceFailureState"),
     ("reference.thermal.state", "reference.workspace"), ("reference.workspace",)),
    ("thermal_integrate", "EFReferenceThermalIntegrate",
     ("ReferenceThermalModel", "ReferenceThermalState", "ReferenceThermalWorkspace",
      "ReferenceFailureState"),
     ("reference.thermal.state", "reference.workspace"), ("reference.workspace",)),
    ("motion_force", "EFReferenceMotionForce",
     ("ReferenceMotionModel", "ReferenceMotionState", "ReferenceMotionWorkspace", "ReferenceFailureState"),
     ("reference.motion.state", "reference.workspace"), ("reference.workspace",)),
    ("motion_integrate", "EFReferenceMotionIntegrate",
     ("ReferenceMotionModel", "ReferenceMotionState", "ReferenceMotionWorkspace",
      "ReferenceFailureState"),
     ("reference.motion.state", "reference.workspace"), ("reference.workspace",)),
    ("publish", "EFReferencePublish",
     ("ReferenceThermalModel", "ReferenceThermalState", "ReferenceThermalWorkspace",
      "ReferenceMotionModel", "ReferenceMotionState", "ReferenceMotionWorkspace",
      "Transform", "Velocity", "ReferenceFailureState"),
     ("reference.thermal.state", "reference.motion.state", "reference.workspace"),
     ("reference.thermal.state", "reference.motion.state", "transform", "velocity")),
)


def mechanism_reference_manifest() -> dict:
    manifest = deepcopy(composition.default_compatibility_manifest())
    manifest["composition_id"] = PROFILE_ID
    manifest["requested_profile"] = {"profile_id": PROFILE_ID, "profile_version": "1.0.0"}
    manifest["compatibility_claims"] = ["native.bounded_mechanism_reference.v1"]
    for provider in manifest["providers"]:
        if provider["provider_id"] == "builtin.unit_factory.default":
            provider["configuration"] = {"execution_profile": PROFILE_ID}
    manifest["component_contributions"].extend(
        {"component_id": component, "plugin_id": "builtin.core_runtime",
         "registration_id": f"flecs.component.reference_physics.{suffix}"}
        for component, suffix in COMPONENTS
    )
    previous = composition.DEFAULT_SYSTEMS[-1][0]
    for suffix, node, components, reads, writes in SYSTEMS:
        contribution = f"builtin.system.reference.{suffix}"
        required_services = ["simulation.environment.model"] if suffix == "sample_environment" else []
        manifest["system_contributions"].append({
            "contribution_id": contribution,
            "plugin_id": "builtin.core_runtime",
            "registration_factory_id": f"register_{suffix}",
            "domain": "common",
            "required_services": required_services,
            "required_components": list(components),
            "provided_components": [],
            "semantic_stage_ids": [f"reference.{suffix}.v1"],
            "executable_node_ids": [node],
            "read_state_shards": list(reads),
            "write_state_shards": list(writes),
            "required_barriers": ["stage_publish" if suffix == "publish" else "native_fixed_step"],
            "required_capabilities": [],
            "conflicts": [],
            "after": [previous],
            "before": [],
        })
        for service in required_services:
            manifest["service_bindings"].append({
                "consumer_kind": "system", "consumer_id": contribution,
                "service_key": service, "provider_id": "builtin.environment.default",
            })
        previous = contribution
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


def generated_artifacts() -> dict[Path, str]:
    requested = composition.normalize_manifest(mechanism_reference_manifest())
    resolved = composition.resolve_manifest(requested)
    plan = closed_reference_plan(requested, resolved)
    payload = _pretty(resolved)
    chunks = [payload[offset:offset + 8000] for offset in range(0, len(payload), 8000)]
    rendered = "\n".join(f'    R"EFJSON({chunk})EFJSON",' for chunk in chunks)
    components, kernel_systems, systems = evidence._registry_graph()
    components.extend(
        {"component_id": component, "registration_id": f"flecs.component.reference_physics.{suffix}"}
        for component, suffix in COMPONENTS
    )
    previous = systems[-1]["contribution_id"]
    for index, (suffix, *_rest) in enumerate(SYSTEMS):
        contribution = f"builtin.system.reference.{suffix}"
        systems.append({
            "contribution_id": contribution,
            "registration_factory_id": f"register_{suffix}",
            "domain": "common", "stage_id": f"reference.stage.{index:02d}",
            "stage_order": 37 + index, "after_contribution_id": previous,
        })
        previous = contribution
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    stale = []
    for path, expected in generated_artifacts().items():
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != expected:
                stale.append(str(path.relative_to(ROOT)))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(expected, encoding="utf-8", newline="\n")
    if stale:
        print("stale reference composition artifacts: " + ", ".join(stale))
        return 1
    print("reference composition artifacts match" if args.check else "reference composition artifacts generated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
