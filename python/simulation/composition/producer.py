"""Pure bounded Runtime package handoff through the maintained semantic owners.

Callers explicitly supply admitted package resolution, raw pinned bundle inputs,
and actual producer source bytes. There is no native execution or I/O here.
"""
from __future__ import annotations

from typing import Any, Mapping

from python.simulation.composition import manifest, plan
from python.simulation.composition.package_provenance import prepare_runtime_package_handoff

OUTPUT_NAMES = (
    "runtime_composition_request.v1.json",
    "admitted_catalog_lock.v1.json",
    "owner_authority_registry.v1.json",
    "runtime_profile_projection.v1.json",
    "default_compatibility_manifest.requested.json",
    "default_compatibility_manifest.resolved.json",
    "default_resolved_execution_plan.v1.json",
    "runtime_package_provenance.v2.json",
    "runtime_package_diagnostics.v1.json",
    "producer_metadata.v2.json",
)


def produce_runtime_package(
    resolved_package: Mapping[str, Any], raw_artifacts: Mapping[str, bytes], *,
    source_inventory: Mapping[str, bytes],
) -> dict[str, bytes]:
    """Compile all ten products; no output is published on any admission error."""
    admitted, receipts = prepare_runtime_package_handoff(
        resolved_package, raw_artifacts, source_inventory=source_inventory,
    )
    request, lock, registry, projected, backend, requested, resolved = admitted
    closed = plan.build_closed_plan(request, lock, projected, backend, requested, resolved)
    plan.validate_closed_plan(closed, request, lock, projected, backend, requested, resolved)

    # First seven payload encodings remain the historical profiles. In
    # particular the closed plan is compact, not the other six pretty files.
    return dict(zip(OUTPUT_NAMES, (
        *(manifest.pretty_json_text(value).encode("utf-8") for value in
          (request, lock, registry, projected, requested, resolved)),
        manifest.canonical_json_bytes(closed),
        *(manifest.pretty_json_text(value).encode("utf-8") for value in
          receipts),
    )))
