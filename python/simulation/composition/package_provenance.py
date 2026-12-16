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
import hashlib
from pathlib import PurePosixPath
import platform
from typing import Any
import unicodedata

from python.composition.values import thaw_json_value
from python.simulation.composition import manifest, package, profile, projection
from python.simulation.composition.contract_shapes import object_schema


PROVENANCE_SCHEMA_VERSION = "echelon_forge.runtime_package_provenance.v1"
DIAGNOSTICS_SCHEMA_VERSION = "echelon_forge.runtime_package_diagnostics.v1"
METADATA_SCHEMA_VERSION = "echelon_forge.runtime_package_producer_metadata.v1"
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
    "python/composition/__init__.py",
    "python/composition/declarations.py",
    "python/composition/diagnostics.py",
    "python/composition/graph.py",
    "python/composition/identity.py",
    "python/composition/paths.py",
    "python/composition/references.py",
    "python/composition/values.py",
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
        name: hashlib.sha256(source_inventory[name]).hexdigest()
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
    if value.get("canonical_json") != encoded.decode("utf-8") or value.get(identity_field) != hashlib.sha256(encoded).hexdigest():
        raise ValueError(f"{label} sealed identity is invalid")


def _artifact_bindings(
    resolved_package: Mapping[str, Any],
    request: dict[str, Any],
    catalog_lock: dict[str, Any],
    profile_projection: dict[str, Any],
) -> dict[str, str]:
    package.validate_resolved_package(resolved_package)
    if request != package.lower_default_profile(resolved_package["effective_profile"]):
        raise ValueError("runtime package provenance request does not match the effective profile")
    if projection.validate_request(request):
        raise ValueError("runtime package provenance request is outside the admitted request contract")
    if projection.validate_catalog_lock(catalog_lock, request=request):
        raise ValueError("runtime package provenance catalog lock is outside the admitted lock contract")
    # These receipts attest the three already admitted artifact identities;
    # the producer separately validates the projection's manifest-dependent
    # semantic join before handing it to this owner.
    if profile.validate_projection_shape(profile_projection):
        raise ValueError("runtime package provenance profile projection is outside its admitted shape")
    _require_sealed(catalog_lock, "lock_sha256", "catalog lock")
    _require_sealed(profile_projection, "projection_sha256", "profile projection")
    request_sha256 = projection.request_identity(request)
    if manifest.canonical_sha256(request) != request_sha256:
        raise ValueError("runtime package provenance requires the canonical request value")
    if (
        catalog_lock["request_sha256"] != request_sha256
        or profile_projection["request_sha256"] != request_sha256
        or profile_projection["lock_sha256"] != catalog_lock["lock_sha256"]
        or profile_projection["authority_registry_sha256"] != catalog_lock["authority_registry_sha256"]
        or profile_projection["requested_profile"] != request["requested_profile"]
        or profile.projection_identity(profile_projection) != profile_projection["projection_sha256"]
    ):
        raise ValueError("runtime package provenance artifacts are not identity-bound")
    return _artifact_field_values(
        request_sha256, catalog_lock["lock_sha256"], profile_projection["projection_sha256"],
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
) -> dict[str, Any]:
    """Seal the package resolution, actual producer facts and bound artifacts."""
    artifacts = _artifact_bindings(resolved_package, request, catalog_lock, profile_projection)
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
        "provenance_sha256": hashlib.sha256(canonical).hexdigest(),
    }, runtime_package_provenance_schema())


def validate_runtime_package_provenance(
    resolved_package: Mapping[str, Any],
    provenance: Mapping[str, Any],
    *,
    request: dict[str, Any],
    catalog_lock: dict[str, Any],
    profile_projection: dict[str, Any],
    source_inventory: Mapping[str, bytes],
) -> None:
    """Reject bad seals and even internally resealed substitutions of facts."""
    _require_sealed(provenance, "provenance_sha256", "runtime package provenance")
    expected = build_runtime_package_provenance(
        resolved_package,
        request=request,
        catalog_lock=catalog_lock,
        profile_projection=profile_projection,
        source_inventory=source_inventory,
    )
    if provenance != expected:
        raise ValueError("runtime package provenance does not match package resolution, artifacts or producer source")


def build_runtime_package_diagnostics(
    resolved_package: Mapping[str, Any],
    provenance: Mapping[str, Any],
    *,
    request: dict[str, Any],
    catalog_lock: dict[str, Any],
    profile_projection: dict[str, Any],
    source_inventory: Mapping[str, bytes],
) -> dict[str, Any]:
    """Emit success events only for completely bound, verified provenance."""
    validate_runtime_package_provenance(
        resolved_package, provenance,
        request=request, catalog_lock=catalog_lock, profile_projection=profile_projection,
        source_inventory=source_inventory,
    )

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
) -> dict[str, Any]:
    """Produce the explicit neutral replacement for the old producer metadata."""
    validate_runtime_package_provenance(
        resolved_package, provenance,
        request=request, catalog_lock=catalog_lock, profile_projection=profile_projection,
        source_inventory=source_inventory,
    )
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


def _schema(schema_id: str, properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": schema_id,
        "$defs": {
            "ascii": {"type": "string", "minLength": 1, "pattern": manifest.ASCII_PATTERN},
            "semver": {"type": "string", "pattern": manifest.VERSION_RE.pattern},
            "sha256": {"type": "string", "pattern": manifest.HEX64_RE.pattern},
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
                "precedence": {"type": "integer", "minimum": 0},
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
        "runtime_package_provenance.v1.schema.json": runtime_package_provenance_schema(),
        "runtime_package_diagnostics.v1.schema.json": runtime_package_diagnostics_schema(),
        "runtime_package_producer_metadata.v1.schema.json": runtime_package_producer_metadata_schema(),
    }
