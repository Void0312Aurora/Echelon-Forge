from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from python.composition.identity import encode_codepoint_finite_json_bytes
from python.scenario.normalization import clone_scenario_value

from ._resource_index import _ResourceIndex
from .manifest import EnvironmentManifest, EnvironmentObject
from .projection import (
    EnvironmentProjectionEvidence, EnvironmentProjectionResult, ProjectedWorldZone,
    _project_object, _projection_profile, project_manifest_to_world_zone_projection,
)
from .validation import validate_environment_manifest


ENVIRONMENT_SUBSTRATE_PROJECTION_SETUP_CONTRACT_VERSION = (
    "environment_substrate.g0_l.projection_setup.v1"
)

WORLD_ZONE_DEFINITION_SURFACE_CODES = (
    "Asphalt",
    "Concrete",
    "HardPacked",
    "Obstacle",
    "SoftDirt",
    "Water",
)


@dataclass(frozen=True)
class EnvironmentProjectionSetupPayload:
    manifest_id: str
    profile_id: str
    target: str
    zones: tuple[dict[str, Any], ...]
    zone_evidence: tuple[dict[str, Any], ...]
    projection_evidence: dict[str, Any]
    contract_version: str = ENVIRONMENT_SUBSTRATE_PROJECTION_SETUP_CONTRACT_VERSION
    no_held_capability_release: bool = True

    def to_metadata(self) -> dict[str, Any]:
        return {
            "contract_version": self.contract_version,
            "manifest_id": self.manifest_id,
            "profile_id": self.profile_id,
            "target": self.target,
            "zones": [clone_scenario_value(zone) for zone in self.zones],
            "zone_evidence": [clone_scenario_value(evidence) for evidence in self.zone_evidence],
            "projection_evidence": clone_scenario_value(self.projection_evidence),
            "no_held_capability_release": bool(self.no_held_capability_release),
        }


@dataclass(frozen=True)
class EnvironmentProjectionSetupResult:
    valid: bool
    fail_closed: bool
    rejection_reason: str
    errors: tuple[str, ...]
    payload: EnvironmentProjectionSetupPayload | None = None

    def to_metadata(self) -> dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "fail_closed": bool(self.fail_closed),
            "rejection_reason": self.rejection_reason,
            "errors": list(self.errors),
            "payload": self.payload.to_metadata() if self.payload else None,
        }


def _failure(reason: str, message: str) -> EnvironmentProjectionSetupResult:
    return EnvironmentProjectionSetupResult(
        valid=False,
        fail_closed=True,
        rejection_reason=reason,
        errors=(message,),
    )


def _zone_fields(zone: ProjectedWorldZone) -> dict[str, Any]:
    fields = zone.to_metadata()
    del fields["source_object_id"]
    return fields


def _zone_evidence(
    manifest: EnvironmentManifest, source_object: EnvironmentObject, evidence: EnvironmentProjectionEvidence,
) -> dict[str, Any]:
    return {
        "source_manifest_id": manifest.manifest_id,
        "source_object_id": source_object.object_id,
        "catalog_ref": source_object.catalog_ref,
        "profile_id": evidence.profile_id,
        "target": evidence.target,
        "branch_membership": [
            membership.to_metadata()
            for membership in source_object.branch_membership
        ],
        "layer_membership": list(source_object.layer_membership),
        "component_ids": [
            component.component_id for component in source_object.components
        ],
        "object_provenance": clone_scenario_value(source_object.provenance),
        "no_held_capability_release": True,
    }


def read_retained_zone_projection(
    manifest: EnvironmentManifest, profile_id: str, payload: dict[str, Any],
) -> tuple[ProjectedWorldZone, ...]:
    """Check each retained row against its selected object, in manifest order.

    A v1 setup requires at least one projected object. Its profile must be
    present in the validated manifest (including when supplied by a generator).
    Do not look up producer inputs or substitute a newly generated setup.
    """
    profile = _projection_profile(manifest, profile_id)
    rows = payload.get("zones")
    if (not validate_environment_manifest(manifest).valid or profile is None or profile.target != "world_zone_definition"
            or not isinstance(rows, list) or not rows):
        raise ValueError("environment_substrate.retained_projection_invalid")
    sources = tuple(item for item in manifest.objects if profile_id in item.projection_profile_ids)
    if len(rows) != len(sources):
        raise ValueError("environment_substrate.retained_zone_inventory_mismatch")
    evidence = EnvironmentProjectionEvidence(
        profile_id, profile.target, tuple(item.object_id for item in sources), (), profile.geometry_simplification,
    )
    zones = []
    dropped: set[str] = set()
    for row, source in zip(rows, sources, strict=True):
        zone = _project_object(source, profile, dropped)
        if (isinstance(zone, EnvironmentProjectionResult) or dropped
                or zone.surface not in WORLD_ZONE_DEFINITION_SURFACE_CODES
                or encode_codepoint_finite_json_bytes(row) != encode_codepoint_finite_json_bytes(_zone_fields(zone))):
            raise ValueError("environment_substrate.retained_zone_mismatch")
        zones.append(zone)
    expected = EnvironmentProjectionSetupPayload(
        manifest.manifest_id, profile_id, profile.target, tuple(rows),
        tuple(_zone_evidence(manifest, item, evidence) for item in sources), evidence.to_metadata(),
    )
    if encode_codepoint_finite_json_bytes(payload) != encode_codepoint_finite_json_bytes(expected.to_metadata()):
        raise ValueError("environment_substrate.retained_projection_evidence_mismatch")
    return tuple(zones)


def build_world_zone_projection_setup_payload(
    manifest: EnvironmentManifest,
    *,
    profile_id: str,
) -> EnvironmentProjectionSetupResult:
    projection = project_manifest_to_world_zone_projection(
        manifest,
        profile_id=profile_id,
    )
    if not projection.valid:
        return EnvironmentProjectionSetupResult(
            valid=False,
            fail_closed=True,
            rejection_reason=projection.rejection_reason,
            errors=projection.errors,
        )
    if projection.evidence is None or not projection.evidence.no_held_capability_release:
        return _failure(
            "environment_substrate_projection_evidence_required",
            "projection setup payload requires no-held-capability evidence",
        )
    if projection.evidence.target != "world_zone_definition":
        return _failure(
            "environment_substrate_projection_target_not_accepted",
            f"projection setup payload does not accept {projection.evidence.target!r}",
        )
    if projection.evidence.dropped_attributes:
        return _failure(
            "environment_substrate_projection_derived_product_forbidden",
            "projection setup payload accepts surface-only zones with no dropped rich attributes",
        )

    object_map = _ResourceIndex(manifest.objects, kind="object", id_field="object_id")
    projected_source_ids = tuple(zone.source_object_id for zone in projection.zones)
    if tuple(projection.evidence.source_object_ids) != projected_source_ids:
        return _failure(
            "environment_substrate_projection_evidence_required",
            "projection source object evidence must match projected zones",
        )

    zones: list[dict[str, Any]] = []
    zone_evidence: list[dict[str, Any]] = []
    for zone in projection.zones:
        if zone.surface not in WORLD_ZONE_DEFINITION_SURFACE_CODES:
            return _failure(
                "environment_substrate_projection_invalid_surface_code",
                f"surface {zone.surface!r} is not an accepted world zone surface code",
            )
        source_object = object_map.get(zone.source_object_id)
        if source_object is None:
            return _failure(
                "environment_substrate_projection_provenance_required",
                f"source object {zone.source_object_id!r} is not present in manifest",
            )
        zones.append(_zone_fields(zone))
        zone_evidence.append(_zone_evidence(manifest, source_object, projection.evidence))

    payload = EnvironmentProjectionSetupPayload(
        manifest_id=manifest.manifest_id,
        profile_id=projection.evidence.profile_id,
        target=projection.evidence.target,
        zones=tuple(zones),
        zone_evidence=tuple(zone_evidence),
        projection_evidence=projection.evidence.to_metadata(),
    )
    return EnvironmentProjectionSetupResult(
        valid=True,
        fail_closed=False,
        rejection_reason="",
        errors=(),
        payload=payload,
    )


__all__ = [
    "ENVIRONMENT_SUBSTRATE_PROJECTION_SETUP_CONTRACT_VERSION",
    "WORLD_ZONE_DEFINITION_SURFACE_CODES",
    "EnvironmentProjectionSetupPayload",
    "EnvironmentProjectionSetupResult",
    "build_world_zone_projection_setup_payload",
    "read_retained_zone_projection",
]
