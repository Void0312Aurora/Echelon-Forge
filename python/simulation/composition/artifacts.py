"""Compute maintained default owner products in dependency order, without I/O."""
from __future__ import annotations

from python.simulation.composition import evidence, manifest, package, plan, profile, projection
from python.simulation.composition.package_provenance import provenance_schemas
from python.simulation.composition.producer import backend_provider_request
from python.simulation.composition.registry_metadata import parse_registry_metadata, render_registry_metadata

RESOURCES = "python/simulation/composition/"
FIXTURES = "tests/architecture/composition/fixtures/"
CONTRACTS = "src/runtime/contracts/composition/"


def default_owner_products(registry_source: str) -> dict[str, bytes]:
    """Render the whole default Runtime DAG; pins attest generated inputs."""
    metadata = parse_registry_metadata(registry_source)
    request = projection.normalize_request(projection.default_request())
    registry = projection.default_authority_registry()
    lock = projection.build_catalog_lock(request, projection.default_entries())
    requested = manifest.normalize_manifest(manifest.default_compatibility_manifest(registry_metadata=metadata))
    resolved = manifest.resolve_manifest(requested)
    projected = profile.build_profile_projection(request, lock, requested, resolved)
    backend = backend_provider_request(lock, resolved)
    closed = plan.build_closed_plan(request, lock, projected, backend, requested, resolved)
    plan.validate_closed_plan(closed, request, lock, projected, backend, requested, resolved)
    observed = evidence.build_evidence(request, lock, projected, backend, resolved, registry_source=registry_source)
    issues = evidence.validate_evidence(observed, request, lock, projected, backend, resolved, registry_source=registry_source)
    if issues:
        raise ValueError("owner-derived composition evidence did not validate")
    pretty = lambda value: manifest.pretty_json_text(value).encode("utf-8")  # noqa: E731
    products = {
        RESOURCES + "_native_registry_metadata_generated.py": render_registry_metadata(metadata).encode("utf-8"),
        CONTRACTS + "simulation_composition_manifest.v1.schema.json": pretty(manifest.manifest_schema()),
        CONTRACTS + "resolved_simulation_composition.v1.schema.json": pretty(manifest.resolved_schema()),
        FIXTURES + "default_compatibility_manifest.requested.json": pretty(requested),
        FIXTURES + "default_compatibility_manifest.resolved.json": pretty(resolved),
        CONTRACTS + "default_compatibility_manifest.v1.generated.h": manifest.render_default_resolved_header(resolved).encode("utf-8"),
        CONTRACTS + "runtime_composition_request.v1.schema.json": pretty(projection.request_schema()),
        CONTRACTS + "admitted_catalog_lock.v1.schema.json": pretty(projection.lock_schema()),
        CONTRACTS + "owner_authority_registry.v1.schema.json": pretty(projection.authority_registry_schema()),
        FIXTURES + "default_runtime_composition_request.v1.json": pretty(request),
        FIXTURES + "default_admitted_catalog_lock.v1.json": pretty(lock),
        FIXTURES + "owner_authority_registry.v1.json": pretty(registry),
        FIXTURES + "invalid_projection_matrix.v1.json": pretty(projection.projection_invalid_matrix(
            "default_runtime_composition_request.v1.json", "default_admitted_catalog_lock.v1.json")),
        CONTRACTS + "runtime_profile_projection.v1.schema.json": pretty(profile.profile_schema()),
        FIXTURES + "default_runtime_profile_projection.v1.json": pretty(projected),
        FIXTURES + "invalid_profile_projection_matrix.v1.json": pretty(profile.invalid_matrix()),
        CONTRACTS + "runtime_backend_provider_request.v1.schema.json": pretty(plan.backend_request_schema()),
        FIXTURES + "default_backend_provider_request.v1.json": pretty(backend),
        CONTRACTS + "resolved_execution_plan.v1.schema.json": pretty(plan.plan_schema()),
        FIXTURES + "default_resolved_execution_plan.v1.json": manifest.canonical_json_bytes(closed),
        CONTRACTS + "resolved_execution_plan.v1.generated.h": plan.generated_header(closed).encode("utf-8"),
        CONTRACTS + "runtime_composition_evidence.v1.schema.json": pretty(evidence.evidence_schema()),
        FIXTURES + "default_runtime_composition_evidence.v1.json": pretty(observed),
        FIXTURES + "invalid_runtime_composition_evidence_matrix.v1.json": pretty(evidence.invalid_matrix()),
        CONTRACTS + "runtime_composition_evidence.v1.generated.h": evidence.generated_header(observed).encode("utf-8"),
    }
    artifact_bytes = {
        "catalog_lock": products[FIXTURES + "default_admitted_catalog_lock.v1.json"],
        "authority_registry": products[FIXTURES + "owner_authority_registry.v1.json"],
        "profile_projection": products[FIXTURES + "default_runtime_profile_projection.v1.json"],
        "requested_manifest": products[FIXTURES + "default_compatibility_manifest.requested.json"],
        "resolved_manifest": products[FIXTURES + "default_compatibility_manifest.resolved.json"],
    }
    products.update({RESOURCES + name: data for name, data in package.default_package_products(artifact_bytes).items()})
    products.update({RESOURCES + "contracts/" + name: pretty(schema) for name, schema in provenance_schemas().items()})
    return products
