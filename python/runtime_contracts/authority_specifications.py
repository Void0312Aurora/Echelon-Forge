"""Five existing Authority declarations: field types, ownership and generated surfaces.

This stdlib-only metadata owner grants no execution authority. Native/JSON Schema
consumers use checked-in generated output; no Python is needed at native startup.
Semantic validation, writer/generation joins and trust remain with their owners.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from echelon_forge_sdk.composition.identity import CANONICAL_JSON_V2
from echelon_forge_sdk.composition.values import freeze_json_value, thaw_json_value
from python.runtime_contracts.contract_scalars import (
    GENERATION_PATTERN, IDENTIFIER_PATTERN, SHA256_PATTERN, SIGNATURE_FIELDS,
)


ENVELOPE_VERSION = "echelon_forge.authority_envelope.v1"
SCHEMA_BASE_URI = "https://echelon-forge.local/contracts/authority/"
ENVELOPE_PROPERTIES = freeze_json_value({
    "canonicalization": {"const": CANONICAL_JSON_V2},
    "domain": {"type": "string", "minLength": 1},
    "envelope_version": {"const": ENVELOPE_VERSION},
    "media_type": {"type": "string", "minLength": 1},
    "payload": {"$ref": "authority_payloads.v1.schema.json"},
    "payload_sha256": {"type": "string", "pattern": SHA256_PATTERN},
    "signatures": {
        "type": "array",
        "items": {
            "type": "object", "additionalProperties": False,
            "required": list(SIGNATURE_FIELDS),
            "properties": {name: {"type": "string", "minLength": 1} for name in SIGNATURE_FIELDS},
        },
    },
})
AUTHORITY_ENVELOPE_FIELDS = frozenset(ENVELOPE_PROPERTIES)


@dataclass(frozen=True, slots=True)
class AuthoritySpec:
    kind: str
    domain: str
    media_type: str
    writer_role: str
    properties: Mapping[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "properties", freeze_json_value(self.properties))

    @property
    def required_fields(self) -> frozenset[str]:
        return frozenset(self.properties)

    @property
    def schema_version(self) -> str:
        return f"echelon_forge.{self.kind}.v1"

    @property
    def contract_version(self) -> str:
        return f"echelon_forge.{self.kind}_contract.v1"

    def payload_schema(self) -> dict[str, Any]:
        return {"type": "object", "additionalProperties": False,
                "required": list(self.properties), "properties": thaw_json_value(self.properties)}


def _spec(kind: str, domain: str, media_type: str, writer_role: str,
          fields: dict[str, Any]) -> AuthoritySpec:
    return AuthoritySpec(kind, domain, media_type, writer_role, {
        "authority_kind": {"const": kind},
        "schema_version": {"const": f"echelon_forge.{kind}.v1"},
        "contract_version": {"const": f"echelon_forge.{kind}_contract.v1"},
        "writer_role": {"const": writer_role},
        **fields,
    })


AUTHORITY_SPECS: dict[str, AuthoritySpec] = {
    'resolved_execution_plan': _spec(
        'resolved_execution_plan', 'composition.execution-plan',
        'application/vnd.echelon-forge.resolved-execution-plan.v1+json', 'plan_compiler',
        {'plan_id': {'type': 'string', 'minLength': 1},
         'writer_generation': {'$ref': '#/$defs/generation'},
         'reader_generation_min': {'$ref': '#/$defs/generation'},
         'reader_generation_max': {'$ref': '#/$defs/generation'},
         'request_sha256': {'$ref': '#/$defs/sha256'},
         'catalog_lock_sha256': {'$ref': '#/$defs/sha256'},
         'profile_projection_sha256': {'$ref': '#/$defs/sha256'},
         'backend_request_sha256': {'$ref': '#/$defs/sha256'},
         'requested_manifest_sha256': {'$ref': '#/$defs/sha256'},
         'resolved_manifest_sha256': {'$ref': '#/$defs/sha256'},
         'composition_id': {'type': 'string', 'minLength': 1},
         'requested_profile': {'type': 'object',
                               'additionalProperties': False,
                               'required': ['profile_id', 'profile_version'],
                               'properties': {'profile_id': {'type': 'string', 'minLength': 1},
                                              'profile_version': {'type': 'string', 'minLength': 1}}},
         'backend': {'type': 'object',
                     'additionalProperties': False,
                     'required': ['provider_id',
                                  'profile_id',
                                  'implementation_version',
                                  'required_capabilities'],
                     'properties': {'provider_id': {'type': 'string', 'minLength': 1},
                                    'profile_id': {'type': 'string', 'minLength': 1},
                                    'implementation_version': {'type': 'string', 'minLength': 1},
                                    'required_capabilities': {'type': 'array',
                                                              'minItems': 1,
                                                              'uniqueItems': True,
                                                              'items': {'type': 'string',
                                                                        'minLength': 1}}}},
         'provider_versions': {'type': 'array',
                               'minItems': 1,
                               'uniqueItems': True,
                               'items': {'type': 'object',
                                         'additionalProperties': False,
                                         'required': ['provider_id', 'implementation_version'],
                                         'properties': {'provider_id': {'type': 'string', 'minLength': 1},
                                                        'implementation_version': {'type': 'string',
                                                                                   'minLength': 1}}}},
         'resolved_manifest': {'$ref': '../composition/resolved_simulation_composition.v1.schema.json'}},
    ),
    'resolved_composition_plan': _spec(
        'resolved_composition_plan', 'composition.resolved-plan',
        'application/vnd.echelon-forge.resolved-composition-plan.v1+json', 'plan_compiler',
        {'adapter_role': {'const': 'legacy_resolved_manifest_reader'},
         'plan_id': {'type': 'string', 'minLength': 1},
         'request_sha256': {'$ref': '#/$defs/sha256'},
         'writer_generation': {'$ref': '#/$defs/generation'},
         'reader_generation_min': {'$ref': '#/$defs/generation'},
         'reader_generation_max': {'$ref': '#/$defs/generation'},
         'source_artifact_sha256': {'$ref': '#/$defs/sha256'},
         'source_artifact_schema_version': {'const': 'echelon_forge.resolved_simulation_composition.v1'},
         'source_request_manifest_binding_sha256': {'$ref': '#/$defs/sha256'},
         'source_requested_manifest_sha256': {'$ref': '#/$defs/sha256'},
         'resolved_plan': {'$ref': '../composition/resolved_simulation_composition.v1.schema.json'}},
    ),
    'release_manifest': _spec(
        'release_manifest', 'release.manifest',
        'application/vnd.echelon-forge.release-manifest.v1+json', 'release_artifact_pipeline',
        {'release_id': {'type': 'string', 'pattern': IDENTIFIER_PATTERN},
         'writer_generation': {'$ref': '#/$defs/generation'},
         'reader_generation_min': {'$ref': '#/$defs/generation'},
         'reader_generation_max': {'$ref': '#/$defs/generation'},
         'package_set': {'type': 'array',
                         'minItems': 1,
                         'uniqueItems': True,
                         'items': {'type': 'object',
                                   'additionalProperties': False,
                                   'required': ['name', 'sha256'],
                                   'properties': {'name': {'type': 'string', 'minLength': 1},
                                                  'sha256': {'$ref': '#/$defs/sha256'}}}},
         'supported_rows': {'type': 'array',
                            'minItems': 1,
                            'uniqueItems': True,
                            'items': {'type': 'string', 'minLength': 1}},
         'provenance_sha256': {'$ref': '#/$defs/sha256'},
         'sbom_sha256': {'$ref': '#/$defs/sha256'},
         'toolchain_identity': {'type': 'string', 'minLength': 1},
         'source_revision': {'type': 'string', 'minLength': 1},
         'compatibility_generation': {'$ref': '#/$defs/generation'},
         'minimum_reader_generation': {'$ref': '#/$defs/generation'},
         'state_schema_generation': {'$ref': '#/$defs/generation'},
         'rollback_policy': {'enum': ['checkpoint-recovery', 'package-restart']},
         'stored_artifact_inventory_sha256': {'$ref': '#/$defs/sha256'},
         'rollback_deadline': {'type': 'string', 'minLength': 1},
         'last_reader_deadline': {'type': 'string', 'minLength': 1},
         'irreversible_write_boundary': {'type': 'string', 'minLength': 1}},
    ),
    'rollout_decision': _spec(
        'rollout_decision', 'release.rollout-decision',
        'application/vnd.echelon-forge.rollout-decision.v1+json', 'release_controller',
        {'decision_id': {'type': 'string', 'minLength': 1},
         'release_id': {'type': 'string', 'minLength': 1},
         'manifest_sha256': {'$ref': '#/$defs/sha256'},
         'plan_sha256': {'$ref': '#/$defs/sha256'},
         'plan_reader_generation_min': {'$ref': '#/$defs/generation'},
         'plan_reader_generation_max': {'$ref': '#/$defs/generation'},
         'predecessor_decision_id': {'type': 'string'},
         'state': {'enum': ['prepared',
                            'shadow',
                            'canary-ready',
                            'production-canary',
                            'adoption-expanding',
                            'rollback-window',
                            'stable',
                            'backed-out']},
         'writer_generation': {'$ref': '#/$defs/generation'},
         'decision_sequence': {'$ref': '#/$defs/generation'},
         'cohort': {'type': 'string', 'minLength': 1},
         'rollback_deadline': {'type': 'string', 'minLength': 1},
         'checkpoint_id': {'type': 'string'},
         'irreversible_write_boundary': {'type': 'string', 'minLength': 1}},
    ),
    'state_checkpoint': _spec(
        'state_checkpoint', 'runtime.state-checkpoint',
        'application/vnd.echelon-forge.state-checkpoint.v1+json', 'runtime_host',
        {'writer_generation': {'$ref': '#/$defs/generation'},
         'checkpoint_id': {'type': 'string', 'minLength': 1},
         'plan_sha256': {'$ref': '#/$defs/sha256'},
         'release_id': {'type': 'string', 'minLength': 1},
         'decision_id': {'type': 'string', 'minLength': 1},
         'run_id': {'type': 'string', 'minLength': 1},
         'host_boot_id': {'type': 'string', 'minLength': 1},
         'incarnation_epoch': {'$ref': '#/$defs/generation'},
         'transfer_fence_sequence': {'$ref': '#/$defs/generation'},
         'world_fragments': {'type': 'array',
                             'minItems': 1,
                             'uniqueItems': True,
                             'items': {'type': 'object',
                                       'additionalProperties': False,
                                       'required': ['world_id',
                                                    'episode_ids',
                                                    'fragment_sequence',
                                                    'state_sha256'],
                                       'properties': {'world_id': {'type': 'string', 'minLength': 1},
                                                      'episode_ids': {'type': 'array',
                                                                      'uniqueItems': True,
                                                                      'items': {'type': 'string',
                                                                                'minLength': 1}},
                                                      'fragment_sequence': {'$ref': '#/$defs/generation'},
                                                      'state_sha256': {'$ref': '#/$defs/sha256'}}}},
         'aggregate_state_sha256': {'$ref': '#/$defs/sha256'},
         'state_schema_generation': {'$ref': '#/$defs/generation'},
         'target_reader_generation_min': {'$ref': '#/$defs/generation'},
         'target_reader_generation_max': {'$ref': '#/$defs/generation'}},
    ),
}


SCHEMA_SHARED_DEFINITIONS = freeze_json_value({'sha256': {'type': 'string', 'pattern': SHA256_PATTERN},
 'generation': {'type': 'string', 'pattern': GENERATION_PATTERN}})


def authority_payloads_schema() -> dict[str, Any]:
    """Render exact field declarations; semantic joins remain independently checked."""
    return {
        "$id": SCHEMA_BASE_URI + "authority_payloads.v1.schema.json",
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "oneOf": [{"$ref": f"#/$defs/{kind}"} for kind in AUTHORITY_SPECS],
        "$defs": {
            **thaw_json_value(SCHEMA_SHARED_DEFINITIONS),
            **{kind: spec.payload_schema() for kind, spec in AUTHORITY_SPECS.items()},
        },
    }


def authority_envelope_schema() -> dict[str, Any]:
    """Select all five existing kinds by exact owner/domain/media, never a fallback."""
    return {
        "$id": SCHEMA_BASE_URI + "authority_envelope.v1.schema.json",
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object", "additionalProperties": False,
        "required": list(ENVELOPE_PROPERTIES),
        "properties": thaw_json_value(ENVELOPE_PROPERTIES),
        "oneOf": [{"properties": {
            "domain": {"const": spec.domain},
            "media_type": {"const": spec.media_type},
            "payload": {"properties": {"authority_kind": {"const": kind}}},
        }} for kind, spec in AUTHORITY_SPECS.items()],
    }
