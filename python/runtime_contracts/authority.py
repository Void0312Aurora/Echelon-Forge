"""Runtime authority identity, envelopes, and owner-specific admission."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Mapping

from python.composition.identity import (
  CANONICAL_JSON_V2,
  IdentityEncodingError,
  normalize_canonical_v2,
)
from python.composition.values import inspect_field_keys
from python.runtime_contracts.authority_identity import (
  AuthorityContractError,
  authority_digest_sha256,
  canonical_json_bytes,
)
from python.runtime_contracts.authority_specifications import (
  AUTHORITY_ENVELOPE_FIELDS,
  AUTHORITY_SPECS,
  ENVELOPE_VERSION,
)
from python.runtime_contracts.contract_scalars import (
  SIGNATURE_FIELDS,
  generation_order_key,
  is_exact_object,
  is_generation,
  is_generation_window_inverted,
  is_identifier,
  is_nonempty_text,
  is_sha256,
  is_sorted_unique,
)
from python.simulation.composition.manifest import (
  RESOLVER_CONTRACT_VERSION,
  RESOLVED_SCHEMA_VERSION,
  canonical_sha256 as manifest_canonical_sha256,
  resolve_manifest,
)


CANONICALIZATION = CANONICAL_JSON_V2


def _require_string(value: Any, field: str, *, identifier: bool = False, nonempty: bool = True) -> None:
  if not isinstance(value, str) or (nonempty and not is_nonempty_text(value)):
    raise AuthorityContractError(f"{field} must be a non-empty string")
  if identifier and not is_identifier(value):
    raise AuthorityContractError(f"{field} must be a bounded identifier")


def _require_sha256(value: Any, field: str) -> None:
  if not is_sha256(value):
    raise AuthorityContractError(f"{field} must be lowercase SHA-256 hex")


def _require_generation(value: Any, field: str) -> None:
  if not is_generation(value):
    raise AuthorityContractError(f"{field} must be a canonical decimal string")


def _require_generation_window(payload: Mapping[str, Any]) -> None:
  for field in ("writer_generation", "reader_generation_min", "reader_generation_max"):
    if field in payload:
      _require_generation(payload[field], field)
  if "reader_generation_min" in payload and "reader_generation_max" in payload:
    if is_generation_window_inverted(payload["reader_generation_min"], payload["reader_generation_max"]):
      raise AuthorityContractError("reader generation window is inverted")


def _require_set_array(value: Any, field: str, *, object_key: str | None = None) -> None:
  if not isinstance(value, list):
    raise AuthorityContractError(f"{field} must be an array")
  if not value:
    raise AuthorityContractError(f"{field} must not be empty")
  if object_key is None:
    if any(not isinstance(item, str) or not item for item in value):
      raise AuthorityContractError(f"{field} must contain non-empty strings")
    if not is_sorted_unique(value, key=lambda item: item.encode("utf-16-be")):
      raise AuthorityContractError(f"{field} must be sorted and duplicate-free")
  else:
    if any(not isinstance(item, dict) or not isinstance(item.get(object_key), str) or not item[object_key] for item in value):
      raise AuthorityContractError(f"{field} objects must have non-empty {object_key}")
    keys = [item[object_key] for item in value]
    if not is_sorted_unique(keys, key=lambda item: item.encode("utf-16-be")):
      raise AuthorityContractError(f"{field} must be sorted and duplicate-free by {object_key}")


def _require_sequence_array(value: Any, field: str) -> None:
  if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
    raise AuthorityContractError(f"{field} must contain non-empty strings")
  if len(set(value)) != len(value):
    raise AuthorityContractError(f"{field} must be duplicate-free")


def _require_signatures(value: Any) -> None:
  if not isinstance(value, list):
    raise AuthorityContractError("signatures must be an array")
  required = frozenset(SIGNATURE_FIELDS)
  for index, item in enumerate(value):
    if not is_exact_object(item, required):
      raise AuthorityContractError(f"signatures[{index}] has an invalid typed context")
    for field in required:
      _require_string(item[field], f"signatures[{index}].{field}")


def validate_resolved_manifest(value: Any) -> None:
  if not isinstance(value, dict):
    raise AuthorityContractError("resolved_plan must be an object")
  expected = {"schema_version", "resolver_contract_version", "requested_manifest_sha256", "provider_construction_order", "system_registration_order", "manifest", "resolved_manifest_sha256"}
  if not is_exact_object(value, expected):
    raise AuthorityContractError("resolved_plan has unknown or missing fields")
  if value["schema_version"] != RESOLVED_SCHEMA_VERSION:
    raise AuthorityContractError("resolved_plan schema version mismatch")
  for field in ("resolver_contract_version", "requested_manifest_sha256", "resolved_manifest_sha256"):
    _require_string(value[field], f"resolved_plan.{field}")
  _require_sha256(value["requested_manifest_sha256"], "resolved_plan.requested_manifest_sha256")
  if value["resolver_contract_version"] != RESOLVER_CONTRACT_VERSION:
    raise AuthorityContractError("resolved_plan resolver contract version mismatch")
  _require_sha256(value["resolved_manifest_sha256"], "resolved_plan.resolved_manifest_sha256")
  for field in ("provider_construction_order", "system_registration_order"):
    _require_sequence_array(value[field], f"resolved_plan.{field}")
  if not isinstance(value["manifest"], dict):
    raise AuthorityContractError("resolved_plan.manifest is not a valid current manifest")
  # An untrusted producer can re-seal any order or requested identity. The
  # manifest owner, not the submitted digest, decides both dependency orders.
  try:
    expected = resolve_manifest(value["manifest"])
  except (TypeError, ValueError) as error:
    raise AuthorityContractError("resolved_plan.manifest is not a valid current manifest") from error
  body = {key: nested for key, nested in value.items() if key != "resolved_manifest_sha256"}
  if manifest_canonical_sha256(body) != value["resolved_manifest_sha256"]:
    raise AuthorityContractError("resolved_plan digest mismatch")
  if value["requested_manifest_sha256"] != expected["requested_manifest_sha256"]:
    raise AuthorityContractError("resolved_plan requested manifest digest mismatch")
  for field in ("provider_construction_order", "system_registration_order"):
    if value[field] != expected[field]:
      raise AuthorityContractError(f"resolved_plan {field} does not match the owner-derived order")
  if value["resolved_manifest_sha256"] != expected["resolved_manifest_sha256"]:
    raise AuthorityContractError("resolved_plan does not match the owner-derived canonical artifact")


def _validate_payload_fields(kind: str, payload: Mapping[str, Any]) -> dict[str, Any]:
  spec = AUTHORITY_SPECS.get(kind) if isinstance(kind, str) else None
  if spec is None:
    raise AuthorityContractError(f"unknown authority kind: {kind}")
  if not isinstance(payload, Mapping):
    raise AuthorityContractError("authority payload must be an object")
  try:
    normalized = normalize_canonical_v2(dict(payload))
  except IdentityEncodingError as error:
    raise AuthorityContractError(str(error)) from None
  fields = inspect_field_keys(normalized, spec.required_fields)
  missing = sorted(fields.missing)
  unknown = sorted(fields.unexpected)
  if missing:
    raise AuthorityContractError(f"{kind} missing required fields: {missing}")
  if unknown:
    raise AuthorityContractError(f"{kind} has unknown fields: {unknown}")
  for field in ("authority_kind", "schema_version", "contract_version", "writer_role"):
    _require_string(normalized[field], field)
  if normalized["authority_kind"] != kind:
    raise AuthorityContractError(f"authority_kind must be {kind!r}")
  if normalized["schema_version"] != f"echelon_forge.{kind}.v1":
    raise AuthorityContractError(f"{kind} schema_version mismatch")
  if normalized["contract_version"] != f"echelon_forge.{kind}_contract.v1":
    raise AuthorityContractError(f"{kind} contract_version mismatch")
  if normalized["writer_role"] != spec.writer_role:
    raise AuthorityContractError(f"{kind} writer_role must be {spec.writer_role!r}")
  _require_generation_window(normalized)
  return normalized


def validate_authority_payload(kind: str, payload: Mapping[str, Any]) -> dict[str, Any]:
  if kind == "resolved_composition_plan":
    raise AuthorityContractError("legacy resolved_composition_plan is qualification-only")
  normalized = _validate_payload_fields(kind, payload)
  if kind == "resolved_execution_plan":
    for field in (
      "plan_id", "composition_id", "request_sha256", "catalog_lock_sha256",
      "profile_projection_sha256", "backend_request_sha256", "requested_manifest_sha256",
      "resolved_manifest_sha256",
    ):
      _require_string(normalized[field], field, identifier=field in {"plan_id", "composition_id"})
      if field.endswith("sha256"):
        _require_sha256(normalized[field], field)
    requested_profile = normalized["requested_profile"]
    if not is_exact_object(requested_profile, {"profile_id", "profile_version"}):
      raise AuthorityContractError("requested_profile fields are not exact")
    _require_string(requested_profile["profile_id"], "requested_profile.profile_id", identifier=True)
    _require_string(requested_profile["profile_version"], "requested_profile.profile_version")
    backend = normalized["backend"]
    if not is_exact_object(backend, {"provider_id", "profile_id", "implementation_version", "required_capabilities"}):
      raise AuthorityContractError("execution-plan backend fields are not exact")
    _require_string(backend["provider_id"], "backend.provider_id", identifier=True)
    _require_string(backend["profile_id"], "backend.profile_id", identifier=True)
    _require_string(backend["implementation_version"], "backend.implementation_version")
    _require_set_array(backend["required_capabilities"], "backend.required_capabilities")
    if not isinstance(normalized["provider_versions"], list) or not normalized["provider_versions"]:
      raise AuthorityContractError("provider_versions must be non-empty")
    for row in normalized["provider_versions"]:
      if not is_exact_object(row, {"provider_id", "implementation_version"}):
        raise AuthorityContractError("provider_versions row fields are not exact")
      _require_string(row["provider_id"], "provider_versions.provider_id", identifier=True)
      _require_string(row["implementation_version"], "provider_versions.implementation_version")
    resolved = normalized["resolved_manifest"]
    if not isinstance(resolved, dict) or not resolved.get("manifest"):
      raise AuthorityContractError("resolved_manifest is not a resolved composition artifact")
    try:
      validate_resolved_manifest(resolved)
      manifest = resolved["manifest"]
      if manifest["composition_id"] != normalized["composition_id"] or manifest["requested_profile"] != normalized["requested_profile"]:
        raise AuthorityContractError("execution-plan composition/profile binding mismatch")
      if (
        manifest["backend_request"]["provider_id"] != backend["provider_id"]
        or manifest["backend_request"]["backend_profile_id"] != backend["profile_id"]
        or manifest["backend_request"]["required_capabilities"] != backend["required_capabilities"]
      ):
        raise AuthorityContractError("execution-plan backend binding mismatch")
      provider_rows = [row for row in manifest["providers"] if row["provider_id"] == backend["provider_id"]]
      if len(provider_rows) != 1 or provider_rows[0]["implementation_version"] != backend["implementation_version"]:
        raise AuthorityContractError("execution-plan backend implementation mismatch")
      expected_versions = [
        {"provider_id": row["provider_id"], "implementation_version": row["implementation_version"]}
        for row in manifest["providers"]
      ]
      if normalized["provider_versions"] != expected_versions:
        raise AuthorityContractError("execution-plan provider versions do not match the resolved manifest")
    except (KeyError, TypeError, ValueError) as error:
      raise AuthorityContractError(f"resolved_manifest rejected: {error}") from error
    if normalized["requested_manifest_sha256"] != resolved["requested_manifest_sha256"] or normalized["resolved_manifest_sha256"] != resolved["resolved_manifest_sha256"]:
      raise AuthorityContractError("execution-plan manifest digest binding mismatch")
  elif kind == "release_manifest":
    _require_string(normalized["release_id"], "release_id", identifier=True)
    _require_set_array(normalized["package_set"], "package_set", object_key="name")
    for item in normalized["package_set"]:
      if not is_exact_object(item, {"name", "sha256"}):
        raise AuthorityContractError("package_set entries have unknown fields")
      _require_sha256(item["sha256"], "package_set.sha256")
    _require_set_array(normalized["supported_rows"], "supported_rows")
    for field in ("provenance_sha256", "sbom_sha256", "stored_artifact_inventory_sha256"):
      _require_sha256(normalized[field], field)
    for field in ("toolchain_identity", "source_revision"):
      _require_string(normalized[field], field)
    _require_generation(normalized["compatibility_generation"], "compatibility_generation")
    _require_generation(normalized["minimum_reader_generation"], "minimum_reader_generation")
    _require_generation(normalized["state_schema_generation"], "state_schema_generation")
    _require_string(normalized["rollback_policy"], "rollback_policy")
    if normalized["rollback_policy"] not in {"checkpoint-recovery", "package-restart"}:
      raise AuthorityContractError("rollback_policy is not an admitted enum")
    for field in ("rollback_deadline", "last_reader_deadline", "irreversible_write_boundary"):
      _require_string(normalized[field], field)
  elif kind == "rollout_decision":
    for field in ("decision_id", "release_id", "cohort", "rollback_deadline", "irreversible_write_boundary"):
      _require_string(normalized[field], field, identifier=field in {"decision_id", "release_id"})
    _require_sha256(normalized["manifest_sha256"], "manifest_sha256")
    _require_sha256(normalized["plan_sha256"], "plan_sha256")
    _require_generation(normalized["plan_reader_generation_min"], "plan_reader_generation_min")
    _require_generation(normalized["plan_reader_generation_max"], "plan_reader_generation_max")
    if is_generation_window_inverted(normalized["plan_reader_generation_min"], normalized["plan_reader_generation_max"]):
      raise AuthorityContractError("rollout plan reader window is inverted")
    _require_generation(normalized["decision_sequence"], "decision_sequence")
    _require_string(normalized["state"], "state")
    if normalized["state"] not in {"prepared", "shadow", "canary-ready", "production-canary", "adoption-expanding", "rollback-window", "stable", "backed-out"}:
      raise AuthorityContractError("rollout state is not an admitted enum")
    if not isinstance(normalized["predecessor_decision_id"], str):
      raise AuthorityContractError("predecessor_decision_id must be a string")
    if not isinstance(normalized["checkpoint_id"], str):
      raise AuthorityContractError("checkpoint_id must be a string")
    if normalized["predecessor_decision_id"]:
      _require_string(normalized["predecessor_decision_id"], "predecessor_decision_id", identifier=True)
    if normalized["checkpoint_id"]:
      _require_string(normalized["checkpoint_id"], "checkpoint_id", identifier=True)
  else:
    for field in ("checkpoint_id", "release_id", "decision_id", "run_id", "host_boot_id"):
      _require_string(normalized[field], field, identifier=True)
    for field in ("plan_sha256", "aggregate_state_sha256"):
      _require_sha256(normalized[field], field)
    for field in ("incarnation_epoch", "transfer_fence_sequence", "state_schema_generation"):
      _require_generation(normalized[field], field)
    for field in ("target_reader_generation_min", "target_reader_generation_max"):
      _require_generation(normalized[field], field)
    if is_generation_window_inverted(normalized["target_reader_generation_min"], normalized["target_reader_generation_max"]):
      raise AuthorityContractError("checkpoint target reader window is inverted")
    fragments = normalized["world_fragments"]
    if not isinstance(fragments, list) or not fragments:
      raise AuthorityContractError("world_fragments must be a non-empty ordered array")
    expected_fragment = {"world_id", "episode_ids", "fragment_sequence", "state_sha256"}
    sequences: list[str] = []
    for index, fragment in enumerate(fragments):
      if not is_exact_object(fragment, expected_fragment):
        raise AuthorityContractError(f"world_fragments[{index}] has an invalid shape")
      _require_string(fragment["world_id"], f"world_fragments[{index}].world_id", identifier=True)
      _require_set_array(fragment["episode_ids"], f"world_fragments[{index}].episode_ids")
      _require_generation(fragment["fragment_sequence"], f"world_fragments[{index}].fragment_sequence")
      _require_sha256(fragment["state_sha256"], f"world_fragments[{index}].state_sha256")
      sequences.append(fragment["fragment_sequence"])
    world_ids = [fragment["world_id"] for fragment in fragments]
    if len(set(world_ids)) != len(world_ids):
      raise AuthorityContractError("world_fragments must cover each world exactly once")
    if not is_sorted_unique(sequences, key=generation_order_key):
      raise AuthorityContractError("world_fragments must be ordered and sequence-unique")
  return normalized


def _make_authority_envelope(kind: str, normalized: dict[str, Any]) -> dict[str, Any]:
  spec = AUTHORITY_SPECS[kind]
  payload_bytes = canonical_json_bytes(normalized)
  return {
    "canonicalization": CANONICALIZATION,
    "domain": spec.domain,
    "envelope_version": ENVELOPE_VERSION,
    "media_type": spec.media_type,
    "payload": normalized,
    "payload_sha256": authority_digest_sha256(spec.domain, spec.media_type, payload_bytes),
    "signatures": [],
  }


def _build_authority_envelope(kind: str, payload: Mapping[str, Any]) -> dict[str, Any]:
  normalized = validate_authority_payload(kind, payload)
  return _make_authority_envelope(kind, normalized)


def _validate_authority_envelope(
  envelope: Mapping[str, Any],
  validate_payload: Callable[[str, Mapping[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
  if not isinstance(envelope, Mapping):
    raise AuthorityContractError("authority envelope must be an object")
  try:
    normalized = normalize_canonical_v2(dict(envelope))
  except IdentityEncodingError as error:
    raise AuthorityContractError(str(error)) from None
  if not is_exact_object(normalized, AUTHORITY_ENVELOPE_FIELDS):
    raise AuthorityContractError("authority envelope fields are not exact")
  if normalized["canonicalization"] != CANONICALIZATION:
    raise AuthorityContractError("unsupported canonicalization profile")
  if normalized["envelope_version"] != ENVELOPE_VERSION:
    raise AuthorityContractError("unsupported authority envelope version")
  _require_string(normalized["domain"], "domain")
  _require_string(normalized["media_type"], "media_type")
  if not isinstance(normalized["payload"], dict):
    raise AuthorityContractError("authority envelope payload must be an object")
  _require_signatures(normalized["signatures"])
  payload_kind = normalized["payload"].get("authority_kind")
  spec = AUTHORITY_SPECS.get(payload_kind) if isinstance(payload_kind, str) else None
  if spec is None:
    raise AuthorityContractError("authority envelope payload has unknown kind")
  if normalized["domain"] != spec.domain or normalized["media_type"] != spec.media_type:
    raise AuthorityContractError("authority envelope domain/media type mismatch")
  validate_payload(payload_kind, normalized["payload"])
  expected = authority_digest_sha256(normalized["domain"], normalized["media_type"], canonical_json_bytes(normalized["payload"]))
  _require_sha256(normalized["payload_sha256"], "payload_sha256")
  if normalized["payload_sha256"] != expected:
    raise AuthorityContractError("detached authority digest mismatch")
  return normalized


def validate_authority_envelope(envelope: Mapping[str, Any]) -> dict[str, Any]:
  """Validate the maintained envelope path; historical plan admission is not supported."""
  return _validate_authority_envelope(envelope, validate_authority_payload)


def build_resolved_execution_plan_authority(payload: Mapping[str, Any]) -> dict[str, Any]:
  """Build the resolved execution authority from a closed plan payload.

  Production plan admission uses this owner-complete authority.
  """

  return _build_authority_envelope("resolved_execution_plan", payload)


def build_release_manifest_shell(payload: Mapping[str, Any]) -> dict[str, Any]:
  return _build_authority_envelope("release_manifest", payload)


def build_rollout_decision_shell(payload: Mapping[str, Any]) -> dict[str, Any]:
  return _build_authority_envelope("rollout_decision", payload)


def build_state_checkpoint_shell(payload: Mapping[str, Any]) -> dict[str, Any]:
  return _build_authority_envelope("state_checkpoint", payload)


def validate_authority_chain(plan: Mapping[str, Any], release: Mapping[str, Any], rollout: Mapping[str, Any], checkpoint: Mapping[str, Any]) -> None:
  """Validate the cross-authority identity graph before durable storage."""
  _validate_authority_chain(*(validate_authority_envelope(value) for value in (plan, release, rollout, checkpoint)))


def _validate_authority_chain(plan: Mapping[str, Any], release: Mapping[str, Any], rollout: Mapping[str, Any], checkpoint: Mapping[str, Any]) -> None:
  p = plan["payload"]
  r = release["payload"]
  d = rollout["payload"]
  c = checkpoint["payload"]
  if (p["authority_kind"] not in {"resolved_execution_plan", "resolved_composition_plan"} or
      r["authority_kind"] != "release_manifest" or d["authority_kind"] != "rollout_decision" or
      c["authority_kind"] != "state_checkpoint"):
    raise AuthorityContractError("authority chain owner kind mismatch")
  if d["release_id"] != r["release_id"] or c["release_id"] != r["release_id"] or c["decision_id"] != d["decision_id"]:
    raise AuthorityContractError("release/rollout/checkpoint identity binding mismatch")
  if c["plan_sha256"] != plan["payload_sha256"]:
    raise AuthorityContractError("checkpoint plan digest does not match plan envelope")
  if d["plan_sha256"] != plan["payload_sha256"]:
    raise AuthorityContractError("rollout plan digest does not match plan envelope")
  if d["manifest_sha256"] != release["payload_sha256"]:
    raise AuthorityContractError("rollout manifest digest does not match release envelope")
  if d["decision_sequence"] == "0" and d["predecessor_decision_id"]:
    raise AuthorityContractError("initial rollout cannot have a predecessor")
  if d["decision_sequence"] != "0" and not d["predecessor_decision_id"]:
    raise AuthorityContractError("non-initial rollout must name a predecessor")
  if is_generation_window_inverted(r["reader_generation_min"], p["reader_generation_max"]):
    raise AuthorityContractError("plan/release reader generation windows do not overlap")
  if d["checkpoint_id"] and d["checkpoint_id"] != c["checkpoint_id"]:
    raise AuthorityContractError("rollout checkpoint does not match checkpoint envelope")
  if is_generation_window_inverted(d["writer_generation"], c["writer_generation"]):
    raise AuthorityContractError("checkpoint writer generation is older than rollout decision")


def validate_rollout_transition(previous: Mapping[str, Any], current: Mapping[str, Any]) -> None:
  """Validate the monotonic N/N-1 decision transition before storage."""

  previous_payload = validate_authority_envelope(previous)["payload"]
  current_payload = validate_authority_envelope(current)["payload"]
  if previous_payload["authority_kind"] != "rollout_decision" or current_payload["authority_kind"] != "rollout_decision":
    raise AuthorityContractError("rollout transition owner kind mismatch")
  if current_payload["predecessor_decision_id"] != previous_payload["decision_id"]:
    raise AuthorityContractError("rollout predecessor identity mismatch")
  # Both endpoints have already passed the canonical decimal string contract.
  # Increment only the final non-nine digit, including the all-nines carry.
  previous_sequence = previous_payload["decision_sequence"]
  prefix = previous_sequence.rstrip("9")
  trailing_nines = len(previous_sequence) - len(prefix)
  expected = (
    prefix[:-1] + chr(ord(prefix[-1]) + 1) if prefix else "1"
  ) + "0" * trailing_nines
  if current_payload["decision_sequence"] != expected:
    raise AuthorityContractError("rollout decision sequence is not monotonic")
