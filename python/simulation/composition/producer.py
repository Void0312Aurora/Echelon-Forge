"""Pure bounded Runtime package handoff through the maintained semantic owners.

Callers explicitly supply admitted package resolution, raw pinned bundle inputs,
and actual producer source bytes. There is no native execution or I/O here.
"""
from __future__ import annotations

from typing import Any, Mapping

from python.composition.declarations import ContentPin, Declaration, DeclarationIndex, DeclarationKey
from python.composition.references import ExplicitReference, RequiredSlots, bind_references
from python.runtime_contracts.authority import validate_resolved_manifest

from python.simulation.composition import manifest, package, plan, profile, projection
from python.simulation.composition.package_provenance import (
    build_producer_metadata,
    build_runtime_package_diagnostics,
    build_runtime_package_provenance,
)

OUTPUT_NAMES = (
    "runtime_composition_request.v1.json",
    "admitted_catalog_lock.v1.json",
    "owner_authority_registry.v1.json",
    "runtime_profile_projection.v1.json",
    "default_compatibility_manifest.requested.json",
    "default_compatibility_manifest.resolved.json",
    "default_resolved_execution_plan.v1.json",
    "runtime_package_provenance.v1.json",
    "runtime_package_diagnostics.v1.json",
    "producer_metadata.json",
)


def _require_valid(issues: list, label: str) -> None:
    if issues:
        raise ValueError(f"{label} owner admission failed: " + "; ".join(
            f"{item.code}@{item.path}" for item in issues
        ))


def backend_provider_request(lock: Mapping[str, Any], resolved: Mapping[str, Any]) -> dict[str, Any]:
    """Join the actual admitted backend contribution with resolved manifest."""
    backend = resolved["manifest"]["backend_request"]
    entries = [item for item in lock["entries"] if item["category"] == "backend"]
    if len(entries) != 1:
        raise ValueError("resolved plan requires exactly one admitted backend entry")
    return {
        "schema_version": plan.BACKEND_SCHEMA_VERSION,
        "backend_profile_id": backend["backend_profile_id"],
        "provider_id": backend["provider_id"],
        "provider_implementation_version": entries[0]["implementation_version"],
        "required_capabilities": sorted(backend["required_capabilities"]),
    }


def _bind_bundle_artifacts(
    bundle: Mapping[str, Any], raw_artifacts: Mapping[str, bytes],
) -> dict[str, Any]:
    """Bind declared artifact slots to the actual owner-supplied raw byte pins."""
    pins = bundle["artifacts"]
    if set(raw_artifacts) != set(pins):
        raise ValueError("bundle artifact inputs differ from the declared artifact set")
    index = DeclarationIndex()
    consumer = DeclarationKey("runtime.package.profile_bundle", bundle["profile_id"], bundle["profile_version"])
    index.register(Declaration(consumer, "runtime.package.profile_bundle", "profile.bundle"))
    rows = tuple(raw_artifacts.items())
    for ordinal, (name, raw) in enumerate(rows):
        if not isinstance(raw, bytes):
            raise ValueError(f"bundle artifact hash mismatch: {name}")
        target = DeclarationKey("runtime.package.bundle_artifact", name)
        index.register(Declaration(
            target, "runtime.package.bundle_artifact", f"bundle.artifact:{name}", ordinal,
            ContentPin("raw.sha256", package.raw_sha256(raw)),
        ))
    report = bind_references(
        index.snapshot(),
        tuple(ExplicitReference(
            consumer, name, DeclarationKey("runtime.package.bundle_artifact", name),
            "runtime.package.bundle_artifact", ContentPin("raw.sha256", pin["sha256"]),
        ) for name, pin in pins.items()),
        (RequiredSlots(consumer, tuple(pins)),),
    )
    if not report.valid:
        raise ValueError(f"bundle artifact hash mismatch: {report.issues[0].slot}")
    return {
        item.slot: package.parse_runtime_package_json(
            rows[item.target.payload_index][1], f"bundle artifact {item.slot}",
        ) for item in report.bindings.references
    }


def produce_runtime_package(
    resolved_package: Mapping[str, Any], raw_artifacts: Mapping[str, bytes], *,
    source_inventory: Mapping[str, bytes],
) -> dict[str, bytes]:
    """Compile all ten products; no output is published on any admission error."""
    package.validate_resolved_package(resolved_package)
    artifacts = _bind_bundle_artifacts(resolved_package["profile_bundle"], raw_artifacts)

    request = package.lower_default_profile(resolved_package["effective_profile"])
    _require_valid(projection.validate_request(request), "request")
    lock = artifacts["catalog_lock"]
    _require_valid(projection.validate_catalog_lock(lock, request=request), "catalog lock")
    registry = artifacts["authority_registry"]
    _require_valid(projection.validate_authority_registry(registry), "authority registry")
    if registry["registry_sha256"] != lock["authority_registry_sha256"]:
        raise ValueError("owner authority registry does not match admitted lock")
    # Admit the actual supplied template before normalization; normalizing first
    # could manufacture required empty fields. Do not overwrite a mismatched
    # contract version or substitute a separately recomputed document.
    supplied_requested = artifacts["requested_manifest"]
    _require_valid(manifest.validate_manifest(supplied_requested), "manifest")
    if (supplied_requested["requested_profile"] != request["requested_profile"]
            or supplied_requested["composition_id"] != request["requested_profile"]["profile_id"]
            or supplied_requested["contract_versions"] != request["contract_versions"]):
        raise ValueError("low-level manifest template does not match admitted request profile")
    requested = manifest.normalize_manifest(supplied_requested)

    resolved = artifacts["resolved_manifest"]
    validate_resolved_manifest(resolved)
    expected_resolved = manifest.resolve_manifest(requested)
    if manifest.canonical_json_bytes(resolved) != manifest.canonical_json_bytes(expected_resolved):
        raise ValueError("resolved manifest does not match the owner-derived fixture")

    projected = artifacts["profile_projection"]
    _require_valid(profile.validate_profile_projection(projected, request, lock, requested, resolved),
                   "profile projection")
    backend = backend_provider_request(lock, resolved)
    closed = plan.build_closed_plan(request, lock, projected, backend, requested, resolved)
    plan.validate_closed_plan(closed, request, lock, projected, backend, requested, resolved)

    inputs = dict(request=request, catalog_lock=lock, profile_projection=projected,
                  source_inventory=source_inventory)
    provenance = build_runtime_package_provenance(resolved_package, **inputs)
    diagnostics = build_runtime_package_diagnostics(resolved_package, provenance, **inputs)
    metadata = build_producer_metadata(resolved_package, provenance, **inputs)
    # First seven payload encodings remain the historical profiles. In
    # particular the closed plan is compact, not the other six pretty files.
    return dict(zip(OUTPUT_NAMES, (
        *(manifest.pretty_json_text(value).encode("utf-8") for value in
          (request, lock, registry, projected, requested, resolved)),
        manifest.canonical_json_bytes(closed),
        *(manifest.pretty_json_text(value).encode("utf-8") for value in
          (provenance, diagnostics, metadata)),
    )))
