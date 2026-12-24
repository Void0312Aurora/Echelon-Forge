"""Producer-neutral Runtime package receipts.

The pure owner accepts explicit source bytes from the invoking host. It seals
the validated package/request/lock/projection binding, actual interpreter facts
and hashes of the known producer sources. No paths are discovered or read
here, and no dependency-lock or npm facts are invented. The repository CLI
supplies its actual sources; installed consumers supply the corresponding
source-byte inputs explicitly.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from pathlib import PurePosixPath
import platform
from typing import Any
import unicodedata

from echelon_forge_sdk.composition.byte_facts import matches_raw_bytes, raw_sha256
from echelon_forge_sdk.composition.values import thaw_json_value
from python.simulation.composition import manifest, package, plan, projection
from python.simulation.composition.contract_shapes import object_schema


# Version 2 records the actual relocated SDK source paths. The historical
# closed v1 schema files remain immutable; current validation is revision-exact.
PROVENANCE_SCHEMA_VERSION = "echelon_forge.runtime_package_provenance.v2"
DIAGNOSTICS_SCHEMA_VERSION = "echelon_forge.runtime_package_diagnostics.v1"
METADATA_SCHEMA_VERSION = "echelon_forge.runtime_package_producer_metadata.v2"
PRODUCER_PACKAGE = "python.simulation.composition"
PRODUCER = "python"
READY_FOR_NATIVE_VALIDATION = "ready_for_native_validation"
REQUEST_LOCK_VALIDATED = "validated"
DIAGNOSTIC_SEVERITY = "info"

# The finite maintained producer and generation closure. These paths identify
# bytes supplied to this pure owner. The CLI reads the actual files; graph
# generation supplies exactly the generated-source bytes from its preflight.
# Never include produced receipts (which would create a self-hash cycle).
SOURCE_INVENTORY_PATHS = tuple(sorted((
    "python/__init__.py",
    "echelon_forge_sdk/__init__.py",
    "echelon_forge_sdk/composition/__init__.py",
    "echelon_forge_sdk/composition/byte_facts.py",
    "echelon_forge_sdk/composition/declarations.py",
    "echelon_forge_sdk/composition/diagnostics.py",
    "echelon_forge_sdk/composition/graph.py",
    "echelon_forge_sdk/composition/identity.py",
    "echelon_forge_sdk/composition/paths.py",
    "echelon_forge_sdk/composition/references.py",
    "echelon_forge_sdk/composition/values.py",
    "python/runtime_contracts/__init__.py",
    "python/runtime_contracts/authority.py",
    "python/runtime_contracts/authority_identity.py",
    "python/runtime_contracts/authority_specifications.py",
    "python/runtime_contracts/contract_scalars.py",
    "python/runtime_contracts/run_receipt_specifications.py",
    "python/simulation/__init__.py",
    "python/simulation/backend.py",
    "python/simulation/composition/__init__.py",
    "python/simulation/composition/_header_emission.py",
    "python/simulation/composition/_native_registry_metadata_generated.py",
    "python/simulation/composition/artifacts.py",
    "python/simulation/composition/contract_shapes.py",
    "python/simulation/composition/evidence.py",
    "python/simulation/composition/manifest.py",
    "python/simulation/composition/package.py",
    "python/simulation/composition/package_provenance.py",
    "python/simulation/composition/plan.py",
    "python/simulation/composition/producer.py",
    "python/simulation/composition/profile.py",
    "python/simulation/composition/projection.py",
    "python/simulation/composition/registry_metadata.py",
    "src/core/engine/system_contribution_registry_rows.inc",
    "tools/__init__.py",
    "tools/maintenance/__init__.py",
    "tools/maintenance/artifact_publication.py",
    "tools/maintenance/generate_engine_registration_metadata.py",
    "tools/maintenance/generate_run_receipt_contract.py",
    "tools/maintenance/generate_runtime_authority_contracts.py",
    "tools/maintenance/generated_file_checks.py",
    "tools/maintenance/mechanism_reference_composition.py",
    "tools/maintenance/runtime_composition_artifacts.py",
)))


def _source_hashes(source_inventory: Mapping[str, bytes]) -> dict[str, str]:
    if not isinstance(source_inventory, Mapping) or set(source_inventory) != set(SOURCE_INVENTORY_PATHS):
        raise ValueError("producer source inventory differs from the declared source set")
    if any(not isinstance(raw, bytes) for raw in source_inventory.values()):
        raise ValueError("producer source inventory must contain raw source bytes")
    return {
        name: raw_sha256(source_inventory[name])
        for name in SOURCE_INVENTORY_PATHS
    }


def _producer_field_values(
    implementation: Any, version: Any, unicode_version: Any,
    source_inventory: Any, dependency_lock: Any,
) -> dict[str, Any]:
    """The shared producer field declaration, for facts and their schema."""
    return {
        "python_implementation": implementation,
        "python_version": version,
        "unicode_database_version": unicode_version,
        "source_inventory": source_inventory,
        "dependency_lock": dependency_lock,
    }


def _artifact_field_values(request: Any, lock: Any, projection: Any) -> dict[str, Any]:
    """Names of the three admitted runtime artifact identities and their schema."""
    return {
        "request_sha256": request,
        "lock_sha256": lock,
        "profile_projection_sha256": projection,
    }


def _producer_facts(source_inventory: Mapping[str, bytes]) -> dict[str, Any]:
    # Do not assume CPython or infer the Unicode database from a fixed version.
    return {
        "package_name": PRODUCER_PACKAGE,
        **_producer_field_values(
            platform.python_implementation(), platform.python_version(), unicodedata.unidata_version,
            _source_hashes(source_inventory), None,
        ),
    }


def _require_sealed(value: Mapping[str, Any], identity_field: str, label: str) -> None:
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} must be a sealed object")
    payload = {key: item for key, item in value.items() if key not in {"canonical_json", identity_field}}
    encoded = manifest.canonical_json_bytes(payload)
    if value.get("canonical_json") != encoded.decode("utf-8") or not matches_raw_bytes(encoded, sha256=value.get(identity_field)):
        raise ValueError(f"{label} sealed identity is invalid")


def _require_valid(issues: list, label: str) -> None:
    if issues:
        raise ValueError(f"{label} owner admission failed: " + "; ".join(
            f"{item.code}@{item.path}" for item in issues
        ))


def _admit_runtime_package_artifacts(
    resolved_package: Mapping[str, Any], raw_artifacts: Mapping[str, bytes],
) -> tuple[Mapping[str, Any], tuple[dict[str, Any], ...]]:
    """Admit the complete actual raw bundle before declaring readiness.

    Shared by the normal producer and direct receipt builders. Each owner
    independently validates its selected value and joins; the package only
    binds raw bytes and chooses the bounded default profile.
    """
    resolved_package = package.require_raw_package_resolution(resolved_package)
    artifacts = package.bind_bundle_artifacts(resolved_package["profile_bundle"], raw_artifacts)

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
    try:
        manifest.validate_resolved_manifest(resolved)
    except manifest.ResolvedManifestError as error:
        raise ValueError(f"resolved manifest does not match the owner-derived fixture: {error}") from error
    expected_resolved = manifest.resolve_manifest(requested)
    if manifest.canonical_json_bytes(resolved) != manifest.canonical_json_bytes(expected_resolved):
        raise ValueError("resolved manifest does not match the owner-derived fixture")

    projected = artifacts["profile_projection"]
    backend = plan.backend_provider_request(lock, resolved)
    try:
        plan.validate_plan_inputs(request, lock, projected, backend, requested, resolved)
    except plan.ClosedPlanError as error:
        # Preserve the CLI's useful owner-boundary diagnostic while delegating
        # all six-input admission (including backend binding) to the plan
        # owner. Standalone readiness receipts use this same verification.
        if str(error).startswith("profile projection validation failed"):
            raise ValueError(f"profile projection owner admission failed: {error}") from error
        raise
    return resolved_package, (request, lock, registry, projected, backend, requested, resolved)


def _artifact_bindings(
    resolved_package: Mapping[str, Any],
    request: dict[str, Any],
    catalog_lock: dict[str, Any],
    profile_projection: dict[str, Any],
    raw_artifacts: Mapping[str, bytes],
) -> tuple[Mapping[str, Any], dict[str, str]]:
    verified_package, actual = _admit_runtime_package_artifacts(
        resolved_package, raw_artifacts,
    )
    actual_request, actual_lock, _, actual_projection, _, _, _ = actual
    supplied = (request, catalog_lock, profile_projection)
    trusted = (actual_request, actual_lock, actual_projection)
    # Equality alone aliases bool/int or int/float in Python. Match both the
    # actual owner-admitted value and its strict v1 canonical byte profile.
    try:
        bound = all(
            value == expected
            and manifest.canonical_json_bytes(value) == manifest.canonical_json_bytes(expected)
            for value, expected in zip(supplied, trusted)
        )
    except (ValueError, TypeError, UnicodeError):
        bound = False
    if not bound:
        raise ValueError("runtime package provenance artifacts do not match the pinned bundle")
    return verified_package, _artifact_identities(
        actual_request, actual_lock, actual_projection,
    )


def _artifact_identities(request: dict, lock: dict, projection_value: dict) -> dict[str, str]:
    return _artifact_field_values(
        projection.request_identity(request), lock["lock_sha256"], projection_value["projection_sha256"],
    )


def _closed_receipt(value: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    # The schema's root declaration owns the exact field set. Semantic truth is
    # still established by the independent package/artifact binding checks.
    if value.keys() != schema["properties"].keys():
        raise ValueError(f"{schema['$id']} emitted fields differ from its declaration")
    return value


def build_runtime_package_provenance(
    resolved_package: Mapping[str, Any],
    *,
    request: dict[str, Any],
    catalog_lock: dict[str, Any],
    profile_projection: dict[str, Any],
    source_inventory: Mapping[str, bytes],
    raw_artifacts: Mapping[str, bytes],
) -> dict[str, Any]:
    """Seal the package resolution, actual producer facts and bound artifacts."""
    resolved_package, artifacts = _artifact_bindings(
        resolved_package, request, catalog_lock, profile_projection, raw_artifacts,
    )
    return _render_provenance(resolved_package, artifacts, source_inventory)


def _render_provenance(
    resolved_package: Mapping[str, Any], artifacts: dict[str, str], source_inventory: Mapping[str, bytes],
) -> dict[str, Any]:
    descriptor = resolved_package["descriptor"]
    payload = {
        "schema_version": PROVENANCE_SCHEMA_VERSION,
        "package": {
            "package_id": descriptor["package_id"],
            "package_version": descriptor["package_version"],
            "descriptor_sha256": resolved_package["descriptor_sha256"],
        },
        "profile": {
            "profile_id": descriptor["profile"]["profile_id"],
            "profile_version": descriptor["profile"]["profile_version"],
            "definition_sha256": resolved_package["profile_definition_sha256"],
            "bundle_sha256": resolved_package["profile_bundle_sha256"],
        },
        "dependency_resolution": {
            "order": list(resolved_package["dependency_graph"]["order"]),
            "graph_sha256": resolved_package["dependency_graph"]["graph_sha256"],
        },
        "configuration_overlays": thaw_json_value(resolved_package["configuration_overlays"]),
        "producer": _producer_facts(source_inventory),
        "runtime_artifacts": artifacts,
        "canonicalization": manifest.CANONICALIZATION_ID,
        "hash_algorithm": manifest.HASH_ALGORITHM,
    }
    canonical = manifest.canonical_json_bytes(payload)
    return _closed_receipt({
        **payload,
        "canonical_json": canonical.decode("utf-8"),
        "provenance_sha256": raw_sha256(canonical),
    }, runtime_package_provenance_schema())


def validate_runtime_package_provenance(
    resolved_package: Mapping[str, Any],
    provenance: Mapping[str, Any],
    *,
    request: dict[str, Any],
    catalog_lock: dict[str, Any],
    profile_projection: dict[str, Any],
    source_inventory: Mapping[str, bytes],
    raw_artifacts: Mapping[str, bytes],
) -> None:
    """Reject bad seals and even internally resealed substitutions of facts."""
    _verified_provenance(
        resolved_package, provenance,
        request=request,
        catalog_lock=catalog_lock,
        profile_projection=profile_projection,
        source_inventory=source_inventory, raw_artifacts=raw_artifacts,
    )


def _verified_provenance(
    resolved_package: Mapping[str, Any],
    provenance: Mapping[str, Any],
    *,
    request: dict[str, Any],
    catalog_lock: dict[str, Any],
    profile_projection: dict[str, Any],
    source_inventory: Mapping[str, bytes],
    raw_artifacts: Mapping[str, bytes],
) -> tuple[Mapping[str, Any], dict[str, Any]]:
    if not isinstance(provenance, Mapping) or provenance.get("schema_version") != PROVENANCE_SCHEMA_VERSION:
        raise ValueError("unsupported runtime package provenance schema version")
    _require_sealed(provenance, "provenance_sha256", "runtime package provenance")
    verified, artifacts = _artifact_bindings(
        resolved_package, request, catalog_lock, profile_projection, raw_artifacts,
    )
    expected = _render_provenance(verified, artifacts, source_inventory)
    if provenance != expected:
        raise ValueError("runtime package provenance does not match package resolution, artifacts or producer source")
    return verified, expected


def build_runtime_package_diagnostics(
    resolved_package: Mapping[str, Any],
    provenance: Mapping[str, Any],
    *,
    request: dict[str, Any],
    catalog_lock: dict[str, Any],
    profile_projection: dict[str, Any],
    source_inventory: Mapping[str, bytes],
    raw_artifacts: Mapping[str, bytes],
) -> dict[str, Any]:
    """Emit success events only for completely bound, verified provenance."""
    _, provenance = _verified_provenance(
        resolved_package, provenance,
        request=request, catalog_lock=catalog_lock, profile_projection=profile_projection,
        source_inventory=source_inventory, raw_artifacts=raw_artifacts,
    )
    return _render_diagnostics(provenance)


def _render_diagnostics(provenance: Mapping[str, Any]) -> dict[str, Any]:
    def event(code: str, subject_id: str) -> dict[str, str]:
        return {"code": code, "severity": DIAGNOSTIC_SEVERITY, "subject_id": subject_id}

    return _closed_receipt({
        "schema_version": DIAGNOSTICS_SCHEMA_VERSION,
        "status": READY_FOR_NATIVE_VALIDATION,
        "package_id": provenance["package"]["package_id"],
        "package_version": provenance["package"]["package_version"],
        "events": [
            event("package.descriptor.validated", provenance["package"]["package_id"]),
            event("dependency.graph.resolved", provenance["dependency_resolution"]["graph_sha256"]),
            *(event("configuration.overlay.applied", overlay["overlay_id"]) for overlay in provenance["configuration_overlays"]),
            event("runtime.request_lock.bound", provenance["runtime_artifacts"]["lock_sha256"]),
            event("runtime.profile_projection.bound", provenance["runtime_artifacts"]["profile_projection_sha256"]),
            event("package.provenance.sealed", provenance["provenance_sha256"]),
        ],
        "summary": {
            "dependency_count": len(provenance["dependency_resolution"]["order"]),
            "overlay_count": len(provenance["configuration_overlays"]),
            "request_lock_binding": REQUEST_LOCK_VALIDATED,
            "provenance_sha256": provenance["provenance_sha256"],
        },
    }, runtime_package_diagnostics_schema())


def build_producer_metadata(
    resolved_package: Mapping[str, Any],
    provenance: Mapping[str, Any],
    *,
    request: dict[str, Any],
    catalog_lock: dict[str, Any],
    profile_projection: dict[str, Any],
    source_inventory: Mapping[str, bytes],
    raw_artifacts: Mapping[str, bytes],
) -> dict[str, Any]:
    """Produce the explicit neutral replacement for the old producer metadata."""
    resolved_package, provenance = _verified_provenance(
        resolved_package, provenance,
        request=request, catalog_lock=catalog_lock, profile_projection=profile_projection,
        source_inventory=source_inventory, raw_artifacts=raw_artifacts,
    )
    return _render_metadata(resolved_package, provenance)


def _render_metadata(
    resolved_package: Mapping[str, Any], provenance: Mapping[str, Any],
) -> dict[str, Any]:
    facts = deepcopy(provenance["producer"])
    facts.pop("package_name")
    bundle = resolved_package["profile_bundle"]
    return _closed_receipt({
        "schema_version": METADATA_SCHEMA_VERSION,
        "producer": PRODUCER,
        "package": PRODUCER_PACKAGE,
        **facts,
        "profile_id": provenance["profile"]["profile_id"],
        **deepcopy(provenance["runtime_artifacts"]),
        "request_lock_binding": REQUEST_LOCK_VALIDATED,
        "runtime_package_id": provenance["package"]["package_id"],
        "runtime_package_version": provenance["package"]["package_version"],
        "runtime_package_descriptor_sha256": provenance["package"]["descriptor_sha256"],
        "runtime_package_dependency_graph_sha256": provenance["dependency_resolution"]["graph_sha256"],
        "runtime_package_provenance_sha256": provenance["provenance_sha256"],
        "applied_configuration_overlays": [row["overlay_id"] for row in provenance["configuration_overlays"]],
        "profile_definition_sha256": provenance["profile"]["definition_sha256"],
        "profile_bundle_sha256": provenance["profile"]["bundle_sha256"],
        "artifact_source": bundle["artifact_source"],
        "low_level_manifest_fixture": PurePosixPath(bundle["artifacts"]["requested_manifest"]["path"]).name,
        "resolved_manifest_fixture": PurePosixPath(bundle["artifacts"]["resolved_manifest"]["path"]).name,
    }, runtime_package_producer_metadata_schema())


def prepare_runtime_package_handoff(
    resolved_package: Mapping[str, Any], raw_artifacts: Mapping[str, bytes],
    *, source_inventory: Mapping[str, bytes],
) -> tuple[tuple[dict[str, Any], ...], tuple[dict[str, Any], ...]]:
    """Return admitted source values and their receipts, not native admission.

    The normal producer owns plan assembly and the all-or-no output handoff.
    Verify the actual source values once and render this invocation's own
    receipts, without a second or third expensive replay merely to check a
    local value we just produced. Direct receipt entry points still revalidate
    their independently supplied input/provenance.
    """
    resolved_package, admitted = _admit_runtime_package_artifacts(resolved_package, raw_artifacts)
    request, lock, _, projected, _, _, _ = admitted
    provenance = _render_provenance(
        resolved_package, _artifact_identities(request, lock, projected), source_inventory,
    )
    return admitted, (
        provenance, _render_diagnostics(provenance), _render_metadata(resolved_package, provenance),
    )


def _schema(schema_id: str, properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": schema_id,
        "$defs": {
            "ascii": {"type": "string", "minLength": 1, "pattern": manifest.ASCII_PATTERN},
            "semver": {"type": "string", "pattern": package.SEMVER_PATTERN},
            "sha256": {"type": "string", "pattern": package.SHA256_PATTERN},
        },
        **object_schema({"schema_version": {"const": schema_id}, **properties}),
    }


def _ascii() -> dict[str, str]:
    return {"$ref": "#/$defs/ascii"}


def _semver() -> dict[str, str]:
    return {"$ref": "#/$defs/semver"}


def _sha256() -> dict[str, str]:
    return {"$ref": "#/$defs/sha256"}


def _artifact_fields() -> dict[str, Any]:
    return _artifact_field_values(_sha256(), _sha256(), _sha256())


def _producer_fields() -> dict[str, Any]:
    return _producer_field_values(
        _ascii(), _ascii(), _ascii(),
        object_schema({name: _sha256() for name in SOURCE_INVENTORY_PATHS}),
        {"type": "null"},
    )


def runtime_package_provenance_schema() -> dict[str, Any]:
    return _schema(PROVENANCE_SCHEMA_VERSION, {
        "package": object_schema({
            "package_id": _ascii(),
            "package_version": _semver(),
            "descriptor_sha256": _sha256(),
        }),
        "profile": object_schema({
            "profile_id": _ascii(),
            "profile_version": _semver(),
            "definition_sha256": _sha256(),
            "bundle_sha256": _sha256(),
        }),
        "dependency_resolution": object_schema({
            "order": {"type": "array", "minItems": 1, "uniqueItems": True, "items": _ascii()},
            "graph_sha256": _sha256(),
        }),
        "configuration_overlays": {
            "type": "array",
            "items": object_schema({
                "overlay_id": _ascii(),
                "overlay_version": _semver(),
                "precedence": package.overlay_precedence_schema(),
                "sha256": _sha256(),
            }),
        },
        "producer": object_schema({"package_name": {"const": PRODUCER_PACKAGE}, **_producer_fields()}),
        "runtime_artifacts": object_schema(_artifact_fields()),
        "canonicalization": {"const": manifest.CANONICALIZATION_ID},
        "hash_algorithm": {"const": manifest.HASH_ALGORITHM},
        "canonical_json": _ascii(),
        "provenance_sha256": _sha256(),
    })


def runtime_package_diagnostics_schema() -> dict[str, Any]:
    return _schema(DIAGNOSTICS_SCHEMA_VERSION, {
        "status": {"const": READY_FOR_NATIVE_VALIDATION},
        "package_id": _ascii(),
        "package_version": _semver(),
        "events": {
            "type": "array",
            "minItems": 1,
            "uniqueItems": True,
            "items": object_schema({
                "code": _ascii(),
                "severity": {"const": DIAGNOSTIC_SEVERITY},
                "subject_id": _ascii(),
            }),
        },
        "summary": object_schema({
            "dependency_count": {"type": "integer", "minimum": 1},
            "overlay_count": {"type": "integer", "minimum": 0},
            "request_lock_binding": {"const": REQUEST_LOCK_VALIDATED},
            "provenance_sha256": _sha256(),
        }),
    })


def runtime_package_producer_metadata_schema() -> dict[str, Any]:
    return _schema(METADATA_SCHEMA_VERSION, {
        "producer": {"const": PRODUCER},
        "package": {"const": PRODUCER_PACKAGE},
        **_producer_fields(),
        "profile_id": _ascii(),
        **_artifact_fields(),
        "request_lock_binding": {"const": REQUEST_LOCK_VALIDATED},
        "runtime_package_id": _ascii(),
        "runtime_package_version": _semver(),
        "runtime_package_descriptor_sha256": _sha256(),
        "runtime_package_dependency_graph_sha256": _sha256(),
        "runtime_package_provenance_sha256": _sha256(),
        "applied_configuration_overlays": {"type": "array", "uniqueItems": True, "items": _ascii()},
        "profile_definition_sha256": _sha256(),
        "profile_bundle_sha256": _sha256(),
        "artifact_source": {"const": package.ARTIFACT_SOURCE},
        "low_level_manifest_fixture": _ascii(),
        "resolved_manifest_fixture": _ascii(),
    })


def provenance_schemas() -> dict[str, dict[str, Any]]:
    """Return fresh, pure schema values for the central artifact graph."""
    return {
        "runtime_package_provenance.v2.schema.json": runtime_package_provenance_schema(),
        "runtime_package_diagnostics.v1.schema.json": runtime_package_diagnostics_schema(),
        "runtime_package_producer_metadata.v2.schema.json": runtime_package_producer_metadata_schema(),
    }
