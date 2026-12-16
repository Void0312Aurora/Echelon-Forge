"""Pure bounded Runtime package handoff through the maintained semantic owners.

Callers explicitly supply admitted package resolution, raw pinned bundle inputs,
and actual producer source bytes. There is no native execution or I/O here.
"""
from __future__ import annotations

import hashlib
from typing import Any, Mapping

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


def produce_runtime_package(
    resolved_package: Mapping[str, Any], raw_artifacts: Mapping[str, bytes], *,
    source_inventory: Mapping[str, bytes],
) -> dict[str, bytes]:
    """Compile all ten products; no output is published on any admission error."""
    package.validate_resolved_package(resolved_package)
    pins = resolved_package["profile_bundle"]["artifacts"]
    if set(raw_artifacts) != set(pins):
        raise ValueError("bundle artifact inputs differ from the declared artifact set")
    artifacts: dict[str, Any] = {}
    for name, pin in pins.items():
        raw = raw_artifacts[name]
        if not isinstance(raw, bytes) or hashlib.sha256(raw).hexdigest() != pin["sha256"]:
            raise ValueError(f"bundle artifact hash mismatch: {name}")
        artifacts[name] = package.parse_runtime_package_json(raw, f"bundle artifact {name}")

    request = package.lower_default_profile(resolved_package["effective_profile"])
    _require_valid(projection.validate_request(request), "request")
    lock = artifacts["catalog_lock"]
    _require_valid(projection.validate_catalog_lock(lock, request=request), "catalog lock")
    registry = artifacts["authority_registry"]
    _require_valid(projection.validate_authority_registry(registry), "authority registry")
    if registry["registry_sha256"] != lock["authority_registry_sha256"]:
        raise ValueError("owner authority registry does not match admitted lock")
    # Lower the actual admitted manifest owner template, not a second membership table.
    requested = dict(artifacts["requested_manifest"])
    if requested["requested_profile"] != request["requested_profile"] or requested["composition_id"] != request["requested_profile"]["profile_id"]:
        raise ValueError("low-level manifest template does not match admitted request profile")
    requested["contract_versions"] = request["contract_versions"]
    requested = manifest.normalize_manifest(requested)
    _require_valid(manifest.validate_manifest(requested), "manifest")
    resolved = manifest.resolve_manifest(requested)
    if resolved != artifacts["resolved_manifest"]:
        raise ValueError("resolved manifest does not match the owner-derived fixture")
    projected = profile.build_profile_projection(request, lock, requested, resolved)
    if projected != artifacts["profile_projection"]:
        raise ValueError("profile projection does not match the owner-derived fixture")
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
