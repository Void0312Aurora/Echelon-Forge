"""RunReceipt v1 structural declarations; semantic and native checks remain independent.

Order is part of checked-in schema rendering, not a payload ordering rule.
"""

from __future__ import annotations

from typing import Any

from echelon_forge_sdk.composition.identity import CANONICAL_JSON_V2, MAX_SAFE_INTEGER
from echelon_forge_sdk.composition.values import freeze_json_value, thaw_json_value
from python.runtime_contracts.authority_specifications import ENVELOPE_VERSION
from python.runtime_contracts.contract_scalars import (
  GENERATION_PATTERN,
  IDENTIFIER_PATTERN,
  SHA256_PATTERN,
  SIGNATURE_FIELDS,
)

SCHEMA_VERSION = "echelon_forge.run_receipt.v1"
CONTRACT_VERSION = "echelon_forge.run_receipt_contract.v1"
AUTHORITY_KIND = "run_receipt"
WRITER_ROLE = "runtime_host"
DOMAIN = "runtime.run-receipt"
MEDIA_TYPE = "application/vnd.echelon-forge.run-receipt.v1+json"
HASH_ALGORITHM = "sha256"
CANONICALIZATION = CANONICAL_JSON_V2
LIFECYCLE_EVENTS = (
  "journal_admitted", "construction", "validation", "publication", "episode",
  "drain", "rollback", "shutdown", "reclamation", "terminal",
)
COMPLETED_LIFECYCLE = tuple(event for event in LIFECYCLE_EVENTS if event != "rollback")
_TERMINAL_STATES = ("completed", "failed", "cancelled", "rejected", "crashed", "incomplete")
_RETENTION_CLASSES = ("active-release", "rollback-window", "run-retained", "evidence-short")
TERMINAL_STATES = frozenset(_TERMINAL_STATES)
RETENTION_CLASSES = frozenset(_RETENTION_CLASSES)


def _ref(name: str) -> dict[str, Any]:
  return {"$ref": "#/$defs/" + name}


def _object(fields: dict[str, Any], *, order: tuple[str, ...] | None = None) -> dict[str, Any]:
  return {"type": "object", "additionalProperties": False,
          "required": list(order if order is not None else fields), "properties": fields}


def _refs(*fields: tuple[str, str]) -> dict[str, Any]:
  return {name: _ref(kind) for name, kind in fields}


def _array(name: str, *, min_items: int | None = None) -> dict[str, Any]:
  return {"type": "array", **({"minItems": min_items} if min_items is not None else {}), "items": _ref(name)}


_TEXT = {"type": "string", "minLength": 1}
_RETENTION = {"enum": list(_RETENTION_CLASSES)}
_PAYLOAD_ORDER = (
  "authority_kind", "schema_version", "contract_version", "writer_role",
  "receipt_id", "run_id", "attempt_id", "host_boot_id", "incarnation_epoch",
  "writer_generation", "reader_generation_min", "reader_generation_max",
  "admission_binding_sha256", "plan_binding", "release_binding", "executable", "package",
  "build", "platform", "inputs", "backend", "execution_scope", "lifecycle",
  "results", "checkpoints", "qualification_refs", "side_effect_receipts", "completion",
  "terminal_state", "terminal_reason", "journal_id", "journal_last_sequence",
  "journal_last_record_sha256", "retention_class", "hash_algorithm", "authenticity",
)
_ENVELOPE_ORDER = (
  "canonicalization", "domain", "envelope_version", "media_type", "payload",
  "payload_sha256", "signatures",
)

_PAYLOAD = _object({
  "authority_kind": {"const": AUTHORITY_KIND}, "schema_version": {"const": SCHEMA_VERSION},
  "contract_version": {"const": CONTRACT_VERSION}, "writer_role": {"const": WRITER_ROLE},
  "hash_algorithm": {"const": HASH_ALGORITHM},
  **{name: _TEXT for name in ("receipt_id", "run_id", "attempt_id", "host_boot_id", "journal_id")},
  **_refs(("incarnation_epoch", "generation"), ("writer_generation", "generation"),
          ("reader_generation_min", "generation"), ("reader_generation_max", "generation"),
          ("admission_binding_sha256", "sha256"), ("journal_last_sequence", "safe_integer"),
          ("journal_last_record_sha256", "sha256")),
  "terminal_state": {"enum": list(_TERMINAL_STATES)}, "terminal_reason": _TEXT,
  "retention_class": _RETENTION,
  **{name: _ref(name) for name in ("plan_binding", "release_binding", "executable",
                                   "package", "build", "platform", "inputs", "backend",
                                   "execution_scope")},
  "lifecycle": _array("lifecycle_event", min_items=1),
  **{name: _ref(name) for name in ("results", "checkpoints")},
  "qualification_refs": _array("reference"), "side_effect_receipts": _array("side_effect"),
  "completion": _ref("completion"), "authenticity": _ref("authenticity"),
}, order=_PAYLOAD_ORDER)
_PAYLOAD["allOf"] = [{
  "if": {"properties": {"terminal_state": {"const": "completed"}}},
  "then": {"properties": {"results": {"properties": {"output_artifacts": {"minItems": 1}}}}},
}]

_DEFS = {
  "sha256": {"type": "string", "pattern": SHA256_PATTERN},
  "generation": {"type": "string", "pattern": GENERATION_PATTERN},
  "safe_integer": {"type": "integer", "minimum": 0, "maximum": MAX_SAFE_INTEGER},
  "text": _TEXT, "id": {"type": "string", "pattern": IDENTIFIER_PATTERN},
  "digest_map": {"type": "object", "minProperties": 1, "additionalProperties": _ref("sha256")},
  "plan_binding": _object(_refs(
    ("plan_id", "id"), ("plan_sha256", "sha256"), ("request_sha256", "sha256"),
    ("plan_generation", "generation"), ("plan_canonical_sha256", "sha256"),
    ("plan_location", "text"), ("request_canonical_sha256", "sha256"),
    ("request_location", "text"), ("compiler_identity", "text"), ("compiler_version", "text"),
  )),
  "release_binding": _object(_refs(
    ("release_id", "id"), ("release_manifest_sha256", "sha256"),
    ("rollout_decision_id", "id"), ("rollout_decision_sha256", "sha256"),
    ("provenance_sha256", "sha256"), ("sbom_sha256", "sha256"), ("attestation_sha256", "sha256"),
  )),
  "executable": _object({
    **_refs(("identity", "id"), ("version", "text"), ("digest", "sha256"),
            ("native_module_digests", "digest_map")),
    "plugin_digests": {"type": "object", "additionalProperties": _ref("sha256")},
  }),
  "package": _object(_refs(
    ("identity", "id"), ("version", "text"), ("digest", "sha256"),
    ("wheel_digest", "sha256"), ("dependency_graph_sha256", "sha256"),
  )),
  "build": _object({
    "source_revision": _ref("text"), "dirty": {"type": "boolean"},
    **{name: _ref("text") for name in ("build_mode", "linker", "toolchain", "cxx_abi", "python_abi", "node_abi")},
  }),
  "platform": _object({
    **{name: _ref("text") for name in ("os", "architecture", "compiler", "standard_library", "cpu", "gpu", "driver")},
    "runtime_dependency_digests": _ref("digest_map"),
  }),
  "inputs": _object({
    **{name: _ref("text") for name in ("scenario_id", "content_id", "database_id",
                                      "configuration_id", "seed_policy", "seed_value", "seed_stream_id")},
    "artifacts": _ref("digest_map"),
  }),
  "backend": _object({
    **{name: _ref("text") for name in ("profile_id", "backend_provider_id", "backend_implementation_version", "determinism_profile")},
    **_refs(("system_graph_sha256", "sha256"), ("stage_contract_sha256", "sha256")),
  }),
  "execution_scope": _object({
    "world_ids": _array("id", min_items=1), "entity_ids": _array("id"),
    "episode_ids": _array("id", min_items=1), "request_ids": _array("id", min_items=1),
    "epochs": _object({name: _ref("generation") for name in ("world", "entity", "episode", "request")}),
  }),
  "lifecycle_event": _object({
    "sequence": _ref("safe_integer"), "event": {"enum": list(LIFECYCLE_EVENTS)},
    **_refs(("timestamp", "text"), ("epoch", "generation"), ("durable_sequence", "safe_integer")),
  }),
  "results": _object({
    "result_digest": {"anyOf": [{"const": ""}, _ref("sha256")]},
    "output_artifacts": _array("output_artifact"),
    "native_validation": _object({
      "accepted": {"type": "boolean"}, **_refs(("validator_id", "id"), ("evidence_sha256", "sha256")),
    }),
  }),
  "checkpoint_ref": _object(_refs(
    ("checkpoint_id", "id"), ("checkpoint_sha256", "sha256"), ("validation_sha256", "sha256"),
    ("state_schema_generation", "generation"), ("retrieval_location", "text"),
  )),
  "checkpoints": _object({name: _array("checkpoint_ref") for name in ("source_refs", "created_refs")}),
  "reference": _object(_refs(("identity", "id"), ("digest", "sha256"))),
  "side_effect": _object(_refs(("identity", "id"), ("digest", "sha256"),
                               ("media_type", "text"), ("retrieval_location", "text"))),
  "completion": _object({"created_at": _ref("text"), "finalized_at": _ref("text"), "durable_ack": {"const": True}}),
  "output_artifact": _object({
    **_refs(("name", "id"), ("digest", "sha256"), ("media_type", "text"),
            ("size", "safe_integer"), ("availability", "text")),
    "retention_class": _RETENTION, "retrieval_location": _ref("text"),
  }),
  "signature": _object({name: _ref("text") for name in SIGNATURE_FIELDS}),
  "authenticity": _object({"attestation_sha256": _ref("sha256"), "signatures": _array("signature")}),
}

_SCHEMA = freeze_json_value({
  "$id": "https://echelon-forge.local/contracts/ledger/run_receipt.v1.schema.json",
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  **_object({
    "canonicalization": {"const": CANONICALIZATION},
    "domain": {"const": DOMAIN}, "envelope_version": {"const": ENVELOPE_VERSION},
    "media_type": {"const": MEDIA_TYPE},
    # Historical payload_sha256 schema is inline, not a $ref.
    "payload_sha256": {"type": "string", "pattern": SHA256_PATTERN},
    "signatures": _array("signature"),
    "payload": _PAYLOAD,
  }, order=_ENVELOPE_ORDER),
  "$defs": _DEFS,
})
PAYLOAD_REQUIRED_FIELDS = frozenset(_PAYLOAD_ORDER)
REQUIRED_FIELDS = frozenset(_ENVELOPE_ORDER)


def required_fields(definition: str, child: str | None = None) -> frozenset[str]:
  """Read exact object-field declarations without sharing cross-field admission."""
  schema = _SCHEMA["$defs"][definition]
  if child is not None:
    schema = schema["properties"][child]
  return frozenset(schema["required"])


CHECKPOINT_REF_FIELDS = required_fields("checkpoint_ref")


def run_receipt_schema() -> dict[str, Any]:
  """Return a fresh schema snapshot without accessing repository files."""
  return thaw_json_value(_SCHEMA)
