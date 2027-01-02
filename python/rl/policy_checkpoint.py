"""Stable-Baselines policy checkpoint loading without runtime bootstrap side effects.

Callers own repository/runtime import configuration. Production entry points can
therefore keep the installed-wheel fallback provided by ``configure_repo_imports``,
while diagnostics tools may still fail closed with ``ensure_repo_imports`` before
importing this module.
"""

from __future__ import annotations

import base64
from copy import deepcopy
import hashlib
import io
import json
import math
import os
import zipfile
from typing import Any, Mapping

from python.composition.byte_facts import RawFileSnapshot
from python.composition.declarations import ContentPin
from python.composition.identity import reject_duplicate_json_pairs
from python.composition.values import strict_json_equal
from python.rl.policy_algo.model_contracts import (
    LaunchDecisionContractError,
    LaunchDecisionOwnerContract,
    launch_decision_surface_active,
    resolve_launch_decision_contract,
)
from python.rl.sb3_checkpoint_resource import (
    SB3CheckpointReceipt, SB3CheckpointSelection, _SB3CheckpointSnapshot, _capture_sb3_checkpoint,
    _digest, _sidecar_path, _zip_path, receipt_path,
)


LAUNCH_DECISION_CHECKPOINT_SCHEMA_VERSION = "launch_decision_checkpoint_v1"
LAUNCH_DECISION_SIDECAR_SCHEMA_VERSION = "launch_decision_checkpoint_sidecar_v1"


class LaunchDecisionMigrationError(ValueError):
    """Raised when checkpoint/optimizer/replay state cannot be reconciled."""


def _canonical_fingerprint(value: Any) -> str:
    def normalize(item: Any) -> Any:
        # Runtime config translation replaces registry strings such as
        # ``TemporalTransformerExtractor`` with the actual Python class.  Treat
        # the class name as the canonical serialized identity so pre-load and
        # post-translation configurations fingerprint identically.
        if isinstance(item, type):
            return item.__name__
        if isinstance(item, Mapping):
            return {
                str(key): normalize(value)
                for key, value in sorted(item.items(), key=lambda pair: str(pair[0]))
            }
        if isinstance(item, (list, tuple)):
            return [normalize(value) for value in item]
        if hasattr(item, "detach") and hasattr(item, "cpu") and hasattr(item, "numpy"):
            array = item.detach().cpu().contiguous().numpy()
            return {
                "shape": [int(value) for value in array.shape],
                "dtype": str(array.dtype),
                "sha256": hashlib.sha256(array.tobytes()).hexdigest(),
            }
        if hasattr(item, "shape") and hasattr(item, "tobytes"):
            array = item
            return {
                "shape": [int(value) for value in array.shape],
                "dtype": str(getattr(array, "dtype", type(array).__name__)),
                "sha256": hashlib.sha256(array.tobytes()).hexdigest(),
            }
        return item

    payload = json.dumps(normalize(value), sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


_STATE_MANIFESTS = ("state_dict_manifest", "optimizer_manifest", "replay_manifest")
_SIDECAR_FIELDS = ("owner_contract", "source_config_fingerprint", *_STATE_MANIFESTS, "migration")


def _manifest_only(envelope: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": LAUNCH_DECISION_SIDECAR_SCHEMA_VERSION,
        "checkpoint_schema_version": envelope.get("schema_version"),
        **{key: envelope[key] for key in _SIDECAR_FIELDS},
    }


def _migration_metadata(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise LaunchDecisionMigrationError("checkpoint migration metadata must be a mapping")
    required = {
        "schema_version",
        "source_mode",
        "resolved_mode",
        "source_explicit",
        "compatibility_mode",
        "compatibility_precedence",
        "migration_id",
    }
    missing = sorted(required.difference(value))
    if missing:
        raise LaunchDecisionMigrationError(
            "checkpoint migration metadata is missing: " + ", ".join(missing)
        )
    return {str(key): value[key] for key in sorted(value)}


def _tensor_manifest(value: Any) -> dict[str, Any]:
    shape = getattr(value, "shape", None)
    if shape is None:
        return {
            "shape": None,
            "dtype": type(value).__name__,
            "content_fingerprint": _canonical_fingerprint(value),
        }
    try:
        normalized_shape = [int(item) for item in shape]
    except Exception as exc:  # pragma: no cover - defensive serialization boundary
        raise LaunchDecisionMigrationError(f"state entry has an unreadable shape: {value!r}") from exc
    return {
        "shape": normalized_shape,
        "dtype": str(getattr(value, "dtype", type(value).__name__)),
        "content_fingerprint": _canonical_fingerprint(value),
    }


def _value_manifest(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _value_manifest(item)
            for key, item in sorted(value.items(), key=lambda item: str(item[0]))
        }
    if isinstance(value, (list, tuple)):
        return [_value_manifest(item) for item in value]
    return _tensor_manifest(value)


def _value_shape(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _value_shape(item)
            for key, item in sorted(value.items(), key=lambda item: str(item[0]))
        }
    shape = getattr(value, "shape", None)
    if shape is not None:
        try:
            return [int(item) for item in shape]
        except Exception:
            return None
    if isinstance(value, (list, tuple)):
        if not value:
            return [0]
        nested = _value_shape(value[0])
        return [len(value), *(nested or [])]
    return None


def _state_dict_manifest(state_dict: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    if not isinstance(state_dict, Mapping):
        raise LaunchDecisionMigrationError("checkpoint state_dict must be a mapping")
    return {
        str(key): _tensor_manifest(value)
        for key, value in sorted(state_dict.items(), key=lambda item: str(item[0]))
    }


def _optimizer_manifest(optimizer_state: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(optimizer_state, Mapping):
        raise LaunchDecisionMigrationError("optimizer_state must be a mapping")
    groups = optimizer_state.get("param_groups")
    if not isinstance(groups, (list, tuple)):
        raise LaunchDecisionMigrationError(
            "optimizer_state.param_groups is missing; optimizer compatibility cannot be inferred"
        )
    normalized_groups: list[dict[str, Any]] = []
    for index, group in enumerate(groups):
        if not isinstance(group, Mapping):
            raise LaunchDecisionMigrationError("optimizer_state.param_groups contains a non-mapping group")
        params = group.get("params", ())
        if not isinstance(params, (list, tuple)):
            raise LaunchDecisionMigrationError("optimizer parameter ids must be a list")
        roles = group.get("parameter_roles", ())
        if not isinstance(roles, (list, tuple)):
            raise LaunchDecisionMigrationError("optimizer parameter roles must be a list")
        hyperparameters = {
            str(key): _value_manifest(value)
            for key, value in sorted(group.items(), key=lambda item: str(item[0]))
            if str(key)
            not in {
                "params",
                "parameter_names",
                "parameter_roles",
                "name",
            }
        }
        normalized_groups.append(
            {
                "name": str(group.get("name", f"group_{index}")),
                "parameter_ids": [str(item) for item in params],
                "parameter_roles": [str(item) for item in roles],
                "parameter_names": [str(item) for item in group.get("parameter_names", ())],
                "hyperparameters": hyperparameters,
            }
        )
    if len(normalized_groups) != len(groups):
        raise LaunchDecisionMigrationError("optimizer_state.param_groups contains a non-mapping group")
    state = optimizer_state.get("state", {}) or {}
    if not isinstance(state, Mapping):
        raise LaunchDecisionMigrationError("optimizer_state.state must be a mapping")
    return {
        "groups": normalized_groups,
        "group_names": [group["name"] for group in normalized_groups],
        "group_count": len(normalized_groups),
        "state_keys": sorted(str(key) for key in state),
        "state_shapes": {
            str(key): _value_manifest(value)
            for key, value in sorted(state.items(), key=lambda item: str(item[0]))
        },
        "state_content_fingerprint": _canonical_fingerprint(state),
        "parameter_roles": sorted(
            {
                role
                for group in normalized_groups
                for role in group["parameter_roles"]
            }
        ),
    }


def _optimizer_state_for_manifest(optimizer: Any, policy: Any) -> Mapping[str, Any]:
    """Add stable parameter names/roles to an optimizer state snapshot."""

    state = deepcopy(optimizer.state_dict())
    groups = state.get("param_groups")
    live_groups = getattr(optimizer, "param_groups", None)
    if not isinstance(groups, list) or not isinstance(live_groups, (list, tuple)):
        return state
    named_parameters = {
        id(parameter): str(name) for name, parameter in policy.named_parameters()
    } if hasattr(policy, "named_parameters") else {}
    role_ids = {}
    role_getter = getattr(policy, "_launch_decision_parameter_ids", None)
    if callable(role_getter):
        for role, parameter_ids in role_getter().items():
            for parameter_id in parameter_ids:
                role_ids.setdefault(int(parameter_id), []).append(str(role))
    if len(groups) != len(live_groups):
        return state
    for index, group in enumerate(groups):
        live_parameters = list(live_groups[index].get("params", ()))
        group["parameter_names"] = [
            named_parameters.get(id(parameter), f"parameter_{position}")
            for position, parameter in enumerate(live_parameters)
        ]
        group["parameter_roles"] = sorted(
            {
                role
                for parameter in live_parameters
                for role in role_ids.get(id(parameter), ())
            }
        )
        group.setdefault("name", f"group_{index}")
    return state


def _replay_manifest(replay_state: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(replay_state, Mapping):
        raise LaunchDecisionMigrationError("replay_state must be a mapping")
    required = ("schema_version", "storage", "capacity")
    missing = [key for key in required if key not in replay_state]
    if missing:
        raise LaunchDecisionMigrationError(
            "replay_state is missing identity fields: " + ", ".join(missing)
        )
    row_fields = {
        str(key): replay_state[key]
        for key in sorted(replay_state)
        if str(key).endswith("rows") or str(key) in {"rows", "data"}
    }
    return {
        "schema_version": str(replay_state["schema_version"]),
        "storage": str(replay_state["storage"]),
        "capacity": int(replay_state["capacity"]),
        "keys": sorted(str(key) for key in replay_state.keys()),
        "row_shapes": {
            key: _value_shape(value)
            for key, value in row_fields.items()
        },
        "rows_fingerprint": _canonical_fingerprint(row_fields),
    }


def build_launch_decision_checkpoint_envelope(
    *,
    state_dict: Mapping[str, Any],
    optimizer_state: Mapping[str, Any],
    replay_state: Mapping[str, Any],
    owner_contract: LaunchDecisionOwnerContract | Mapping[str, Any],
    source_config_fingerprint: str | None = None,
    migration: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a serializable envelope with explicit state/optimizer/replay identity."""

    try:
        contract = (
            owner_contract
            if isinstance(owner_contract, LaunchDecisionOwnerContract)
            else LaunchDecisionOwnerContract.from_dict(owner_contract)
        )
    except (TypeError, ValueError) as exc:
        raise LaunchDecisionMigrationError(f"invalid owner contract: {exc}") from exc
    envelope = {
        "schema_version": LAUNCH_DECISION_CHECKPOINT_SCHEMA_VERSION,
        "owner_contract": contract.as_dict(),
        "source_config_fingerprint": source_config_fingerprint,
        "state_dict": dict(state_dict),
        "state_dict_manifest": _state_dict_manifest(state_dict),
        "optimizer_state": dict(optimizer_state),
        "optimizer_manifest": _optimizer_manifest(optimizer_state),
        "replay_state": dict(replay_state),
        "replay_manifest": _replay_manifest(replay_state),
        "migration": _migration_metadata(migration),
    }
    validate_launch_decision_checkpoint_envelope(envelope)
    return envelope


def validate_launch_decision_checkpoint_envelope(
    envelope: Mapping[str, Any],
    *,
    expected_contract: LaunchDecisionOwnerContract | Mapping[str, Any] | None = None,
) -> LaunchDecisionOwnerContract:
    """Validate schema, contract, tensor shapes, optimizer groups, and replay identity."""

    if not isinstance(envelope, Mapping):
        raise LaunchDecisionMigrationError("checkpoint envelope must be a mapping")
    if envelope.get("schema_version") != LAUNCH_DECISION_CHECKPOINT_SCHEMA_VERSION:
        raise LaunchDecisionMigrationError(
            "unsupported launch-decision checkpoint schema: "
            f"{envelope.get('schema_version')!r}"
        )
    try:
        contract = LaunchDecisionOwnerContract.from_dict(envelope["owner_contract"])
    except (KeyError, TypeError, ValueError) as exc:
        raise LaunchDecisionMigrationError(f"invalid checkpoint owner contract: {exc}") from exc
    if expected_contract is not None:
        try:
            expected = (
                expected_contract
                if isinstance(expected_contract, LaunchDecisionOwnerContract)
                else LaunchDecisionOwnerContract.from_dict(expected_contract)
            )
        except (TypeError, ValueError) as exc:
            raise LaunchDecisionMigrationError(f"invalid expected owner contract: {exc}") from exc
        if contract.as_dict() != expected.as_dict():
            raise LaunchDecisionMigrationError(
                "checkpoint owner contract does not match the expected contract; "
                "provide a named migration before loading"
            )

    state_dict = envelope.get("state_dict")
    actual_state_manifest = _state_dict_manifest(state_dict)
    if actual_state_manifest != envelope.get("state_dict_manifest"):
        raise LaunchDecisionMigrationError("state_dict keys/shapes differ from the recorded checkpoint manifest")
    optimizer_state = envelope.get("optimizer_state")
    actual_optimizer_manifest = _optimizer_manifest(optimizer_state)
    if actual_optimizer_manifest != envelope.get("optimizer_manifest"):
        raise LaunchDecisionMigrationError("optimizer groups/state differ from the recorded optimizer manifest")
    replay_state = envelope.get("replay_state")
    actual_replay_manifest = _replay_manifest(replay_state)
    if actual_replay_manifest != envelope.get("replay_manifest"):
        raise LaunchDecisionMigrationError("replay identity differs from the recorded replay manifest")
    return contract


def migrate_launch_decision_checkpoint_envelope(
    envelope: Mapping[str, Any],
    *,
    target_contract: LaunchDecisionOwnerContract | Mapping[str, Any],
    migration_id: str,
) -> dict[str, Any]:
    """Re-emit an unchanged envelope; mode-changing conversion is fail-closed."""

    if not str(migration_id or "").strip():
        raise LaunchDecisionMigrationError("checkpoint mode changes require a non-empty migration_id")
    source = validate_launch_decision_checkpoint_envelope(envelope)
    try:
        target = (
            target_contract
            if isinstance(target_contract, LaunchDecisionOwnerContract)
            else LaunchDecisionOwnerContract.from_dict(target_contract)
        )
    except (TypeError, ValueError) as exc:
        raise LaunchDecisionMigrationError(f"invalid target owner contract: {exc}") from exc
    if source.as_dict() != target.as_dict():
        raise LaunchDecisionMigrationError(
            f"no maintained checkpoint conversion exists for "
            f"{source.mode.value!r} -> {target.mode.value!r}; "
            f"migration_id={migration_id!r} was recorded but no state conversion was performed"
        )
    migrated = deepcopy(dict(envelope))
    migrated["owner_contract"] = target.as_dict()
    migrated["migration"] = {
        "schema_version": "launch_decision_checkpoint_migration_v1",
        "source_mode": source.mode.value,
        "target_mode": target.mode.value,
        "migration_id": str(migration_id),
        "state_artifacts_preserved": True,
    }
    validate_launch_decision_checkpoint_envelope(migrated, expected_contract=target)
    return migrated


def inspect_sb3_launch_decision_checkpoint(model_path: str | _SB3CheckpointSnapshot) -> dict[str, Any]:
    """Read the serialized policy owner mode from an SB3 zip without loading tensors."""

    zip_path = (
        io.BytesIO(model_path.model.data) if isinstance(model_path, _SB3CheckpointSnapshot)
        else _zip_path(model_path)
    )
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            members = zf.namelist()
            if len(set(members)) != len(members):
                raise ValueError("duplicate ZIP member")
            data = json.loads(zf.read("data").decode("utf-8"), object_pairs_hook=reject_duplicate_json_pairs)
    except Exception as exc:
        raise LaunchDecisionMigrationError(f"cannot inspect checkpoint data: {exc}") from exc
    if not isinstance(data, dict):
        raise LaunchDecisionMigrationError("checkpoint data must be an object")
    policy_kwargs = data.get("policy_kwargs", {})
    if not isinstance(policy_kwargs, Mapping):
        raise LaunchDecisionMigrationError("checkpoint data.policy_kwargs is not a mapping")
    config = {"hyperparameters": {"policy_kwargs": dict(policy_kwargs)}}
    try:
        contract = resolve_launch_decision_contract(config)
    except LaunchDecisionContractError as exc:
        raise LaunchDecisionMigrationError(f"checkpoint owner contract is invalid: {exc}") from exc
    return {
        "schema_version": LAUNCH_DECISION_CHECKPOINT_SCHEMA_VERSION,
        "mode": contract.mode.value,
        "owner_contract": contract.as_dict(),
        "policy_kwargs": dict(policy_kwargs),
    }


def _contract_from_training_config(train_config: Mapping[str, Any]) -> LaunchDecisionOwnerContract:
    try:
        return resolve_launch_decision_contract(train_config)
    except LaunchDecisionContractError as exc:
        raise LaunchDecisionMigrationError(f"training owner contract is invalid: {exc}") from exc


def launch_decision_config_fingerprint(train_config: Mapping[str, Any]) -> str:
    """Return the stable identity recorded beside an SB3 checkpoint."""

    return _canonical_fingerprint(train_config)


def _window_classifier_replay_state(model: Any) -> dict[str, Any] | None:
    enabled = bool(getattr(model, "window_classifier_replay_enabled", False))
    replay = getattr(model, "_window_classifier_replay", None)
    if replay is None:
        if enabled:
            raise LaunchDecisionMigrationError(
                "window-classifier replay is enabled but its state surface is unavailable"
            )
        return None

    storage = str(getattr(replay, "storage", "latent"))
    configured_storage = str(getattr(model, "window_classifier_replay_storage", storage))
    if storage not in {"latent", "observation"} or configured_storage != storage:
        raise LaunchDecisionMigrationError(
            "window-classifier replay storage is inconsistent with its state surface"
        )
    capacity = int(getattr(replay, "capacity", 0))
    missing = object()
    if storage == "observation":
        positive_rows = getattr(replay, "positive_observations", missing)
        negative_rows = getattr(replay, "negative_observations", missing)
    else:
        positive_rows = getattr(replay, "positives", missing)
        negative_rows = getattr(replay, "negatives", missing)
    if positive_rows is missing or negative_rows is missing:
        raise LaunchDecisionMigrationError(
            "window-classifier replay state surface is incomplete; "
            "positive and negative rows must both be exposed"
        )
    return {
        "schema_version": "window_classifier_replay_v1",
        "storage": storage,
        "capacity": capacity,
        "positive_rows": [] if positive_rows is None else positive_rows,
        "negative_rows": [] if negative_rows is None else negative_rows,
    }


def _replay_state_for_model(model: Any) -> dict[str, Any]:
    custom_replay = _window_classifier_replay_state(model)
    if custom_replay is not None:
        return custom_replay

    replay_buffer = getattr(model, "replay_buffer", None)
    if replay_buffer is None:
        return {
            "schema_version": "sb3_no_replay_v1",
            "storage": "none",
            "capacity": 0,
            "rows": [],
        }
    rows = getattr(replay_buffer, "observations", None)
    return {
        "schema_version": "sb3_replay_buffer_v1",
        "storage": type(replay_buffer).__name__,
        "capacity": int(getattr(replay_buffer, "buffer_size", 0)),
        "rows": [] if rows is None else rows,
    }


def _check_policy_contract(policy: Any, expected: Mapping[str, Any], *, required: bool) -> None:
    # Standalone manifest tools also support historical state-only witnesses.
    # An executing launch policy must expose the contract it actually uses.
    getter = getattr(policy, "get_launch_decision_owner_contract", None)
    if getter is None and not required:
        return
    actual = getter() if callable(getter) else None
    if not isinstance(actual, LaunchDecisionOwnerContract) or not strict_json_equal(actual.as_dict(), expected):
        raise LaunchDecisionMigrationError(
            "effective policy owner contract is missing or differs from the checkpoint; "
            "declare the effective contributors explicitly or run a named migration"
        )


def _launch_sidecar_bytes(
    *,
    model: Any,
    owner_contract: LaunchDecisionOwnerContract | Mapping[str, Any],
    source_config_fingerprint: str | None = None,
    migration: Mapping[str, Any] | None = None,
    require_owner: bool = False,
) -> bytes:
    """Keep the standalone writer's v1 layout, including native newlines."""

    policy = getattr(model, "policy", None)
    if policy is None or not hasattr(policy, "state_dict"):
        raise LaunchDecisionMigrationError("cannot write launch-decision sidecar without a policy state_dict")
    optimizer = getattr(policy, "optimizer", None)
    if optimizer is None or not hasattr(optimizer, "state_dict"):
        raise LaunchDecisionMigrationError("cannot write launch-decision sidecar without optimizer state")
    envelope = build_launch_decision_checkpoint_envelope(
        state_dict=policy.state_dict(),
        optimizer_state=_optimizer_state_for_manifest(optimizer, policy),
        replay_state=_replay_state_for_model(model),
        owner_contract=owner_contract,
        source_config_fingerprint=source_config_fingerprint,
        migration=migration,
    )
    sidecar = _manifest_only(envelope)
    _check_policy_contract(policy, sidecar["owner_contract"], required=require_owner)
    text = json.dumps(sidecar, indent=2, sort_keys=True) + "\n"
    return text.replace("\n", os.linesep).encode("utf-8")


def write_sb3_launch_decision_sidecar(
    model_path: str,
    *,
    model: Any,
    owner_contract: LaunchDecisionOwnerContract | Mapping[str, Any],
    source_config_fingerprint: str | None = None,
    migration: Mapping[str, Any] | None = None,
) -> str:
    """Persist only the compatibility envelope for an independently saved ZIP."""
    raw = _launch_sidecar_bytes(
        model=model, owner_contract=owner_contract, source_config_fingerprint=source_config_fingerprint,
        migration=migration,
    )
    destination = _sidecar_path(model_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.write_bytes(raw) != len(raw):
        raise OSError(f"short write for launch-decision sidecar: {destination}")
    return str(destination)


def prepare_sb3_checkpoint(
    model_path: str, *, model: Any, train_config: Mapping[str, Any], save_kind: str | None = None,
) -> tuple[dict[str, bytes], SB3CheckpointSelection]:
    """Serialize one training save without opening any destination.

    The entry owns installation. These pins select the bytes just produced,
    not an independently certified release or a claim of resumable World state.
    Explicit save kinds include the receipt in the very same product set;
    existing member-only callers never acquire extra outputs implicitly.
    """
    config = deepcopy(train_config)
    launch = launch_decision_surface_active(config)
    fingerprint = launch_decision_config_fingerprint(config) if launch or save_kind is not None else None
    with io.BytesIO() as stream:
        model.save(stream)
        with zipfile.ZipFile(stream) as archive:
            names = archive.namelist()
            if (len(names) != len(set(names)) or not {"data", "policy.pth", "policy.optimizer.pth"}.issubset(names)
                    or archive.testzip() is not None):
                raise ValueError("sb3.checkpoint.invalid_training_archive")
        body = RawFileSnapshot(_zip_path(model_path), stream.getvalue())
    products = {body.path.name: body.data}
    sidecar_pin = None
    if launch:
        sidecar = RawFileSnapshot(_sidecar_path(model_path), _launch_sidecar_bytes(
            model=model, owner_contract=_contract_from_training_config(config),
            source_config_fingerprint=fingerprint,
            migration=config.get("launch_decision_migration"), require_owner=True,
        ))
        _validated_launch_pair(_SB3CheckpointSnapshot(body, sidecar), config)
        products[sidecar.path.name] = sidecar.data
        sidecar_pin = ContentPin("raw-file-sha256.v1", sidecar.sha256)
    selection = SB3CheckpointSelection(ContentPin("raw-file-sha256.v1", body.sha256), sidecar_pin)
    if save_kind is not None:
        assert fingerprint is not None
        products[receipt_path(model_path).name] = SB3CheckpointReceipt(
            save_kind, type(model).__name__, model.num_timesteps, fingerprint, selection,
        ).encode()
    return products, selection


def _read_sb3_launch_decision_sidecar(model_path: str | _SB3CheckpointSnapshot) -> dict[str, Any]:
    if isinstance(model_path, _SB3CheckpointSnapshot):
        if model_path.sidecar is None:
            raise LaunchDecisionMigrationError("missing retained launch-decision checkpoint sidecar")
        raw = model_path.sidecar.data
        path = model_path.sidecar.path
    else:
        path = _sidecar_path(model_path)
        if not path.exists():
            raise LaunchDecisionMigrationError(
                f"missing launch-decision checkpoint sidecar: {path}; "
                "save a maintained compatibility envelope or run a named migration"
            )
        raw = path.read_bytes()
    try:
        payload = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicate_json_pairs)
    except Exception as exc:
        raise LaunchDecisionMigrationError(f"invalid launch-decision checkpoint sidecar: {path}") from exc
    if not isinstance(payload, dict):
        raise LaunchDecisionMigrationError("launch-decision checkpoint sidecar must be an object")
    if payload.get("schema_version") != LAUNCH_DECISION_SIDECAR_SCHEMA_VERSION:
        raise LaunchDecisionMigrationError(
            f"unsupported launch-decision sidecar schema: {payload.get('schema_version')!r}"
        )
    if payload.get("checkpoint_schema_version") != LAUNCH_DECISION_CHECKPOINT_SCHEMA_VERSION:
        raise LaunchDecisionMigrationError("missing or unsupported checkpoint schema in launch-decision sidecar")
    if payload.keys() != {"schema_version", "checkpoint_schema_version", *_SIDECAR_FIELDS}:
        raise LaunchDecisionMigrationError("missing or unknown launch-decision checkpoint sidecar fields")
    if not all(isinstance(payload[key], dict) for key in _STATE_MANIFESTS):
        raise LaunchDecisionMigrationError("invalid launch-decision checkpoint sidecar manifests")
    return payload


def validate_loaded_sb3_launch_decision_checkpoint(
    model_path: str | _SB3CheckpointSnapshot,
    *,
    model: Any,
    expected_config: Mapping[str, Any],
) -> dict[str, Any]:
    """Compare loaded policy/optimizer/replay identities with its sidecar."""

    if not launch_decision_surface_active(expected_config):
        return {
            "schema_version": LAUNCH_DECISION_CHECKPOINT_SCHEMA_VERSION,
            "skipped": True,
            "reason": "non_launch_policy",
        }

    metadata, sidecar = _validated_launch_pair(model_path, expected_config)
    _check_loaded_launch_model(model, sidecar, require_owner=False)
    return metadata


def _check_loaded_launch_model(model: Any, sidecar: Mapping[str, Any], *, require_owner: bool) -> None:
    policy = getattr(model, "policy", None)
    optimizer = getattr(policy, "optimizer", None) if policy is not None else None
    if policy is None or optimizer is None:
        raise LaunchDecisionMigrationError("loaded checkpoint has no policy/optimizer compatibility surface")
    _check_policy_contract(policy, sidecar["owner_contract"], required=require_owner)
    actual = {
        "state_dict_manifest": _state_dict_manifest(policy.state_dict()),
        "optimizer_manifest": _optimizer_manifest(
            _optimizer_state_for_manifest(optimizer, policy)
        ),
        "replay_manifest": _replay_manifest(_replay_state_for_model(model)),
    }
    for key, value in actual.items():
        if not strict_json_equal(sidecar[key], value):
            raise LaunchDecisionMigrationError(
                f"loaded checkpoint {key} differs from its sidecar; "
                "restore the exact artifact or run a named migration"
            )


def validate_sb3_checkpoint_against_config(
    model_path: str | _SB3CheckpointSnapshot,
    train_config: Mapping[str, Any],
) -> dict[str, Any]:
    """Fail closed when a checkpoint's owner mode differs from a run config."""

    if not launch_decision_surface_active(train_config):
        return {
            "schema_version": LAUNCH_DECISION_CHECKPOINT_SCHEMA_VERSION,
            "skipped": True,
            "reason": "non_launch_policy",
        }

    metadata, _ = _validated_launch_pair(model_path, train_config)
    return metadata


def _validated_launch_pair(
    model_path: str | _SB3CheckpointSnapshot, train_config: Mapping[str, Any],
    *, initialization_target: Any | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return the same decoded sidecar for configuration and loaded state checks."""
    metadata = inspect_sb3_launch_decision_checkpoint(model_path)
    expected = _contract_from_training_config(train_config).as_dict()
    sidecar = _read_sb3_launch_decision_sidecar(model_path)
    # Compare wire values directly. from_dict accepts defaults and coercions
    # appropriate for internal builders, not for a persisted owner declaration.
    if not strict_json_equal(sidecar["owner_contract"], expected) or metadata["owner_contract"] != expected:
        raise LaunchDecisionMigrationError(
            f"checkpoint or sidecar owner contract differs from training contract {expected['mode']!r}; "
            "run an explicit checkpoint migration first"
        )
    fingerprint = sidecar["source_config_fingerprint"]
    if initialization_target is not None:
        # A new run can change non-owner settings. Its policy, not its entire
        # training configuration, must match the selected source contract.
        _check_policy_contract(initialization_target.policy, expected, required=True)
        if fingerprint is not None and not _digest(fingerprint):
            raise LaunchDecisionMigrationError("invalid checkpoint sidecar source configuration fingerprint")
    elif fingerprint is not None and fingerprint != launch_decision_config_fingerprint(train_config):
        raise LaunchDecisionMigrationError(
            "checkpoint sidecar source configuration differs from the requested training configuration; "
            "run an explicit configuration migration first"
        )
    expected_migration = _migration_metadata(train_config.get("launch_decision_migration"))
    if not strict_json_equal(sidecar["migration"], expected_migration):
        raise LaunchDecisionMigrationError(
            "checkpoint migration metadata differs from the requested training configuration; "
            "run the named configuration migration before loading"
        )
    return metadata, sidecar


def _historical_policy_class_override(snapshot: _SB3CheckpointSnapshot):
    try:
        with zipfile.ZipFile(io.BytesIO(snapshot.model.data), "r") as zf:
            data = json.loads(zf.read("data").decode("utf-8"))
            serialized = data.get("policy_class", {})
            if not isinstance(serialized, dict) or ":serialized:" not in serialized:
                return None
            blob = base64.b64decode(serialized[":serialized:"])
    except Exception:
        return None

    if b"HierarchicalMoEExecutionPolicy" in blob:
        from python.rl.policy_algo.policies import HierarchicalMoEExecutionPolicy

        return HierarchicalMoEExecutionPolicy
    if b"SquashedMultiInputPolicy" in blob:
        from python.rl.policy_algo.policies import SquashedMultiInputPolicy

        return SquashedMultiInputPolicy
    return None


def load_sb3_policy(
    model_path: str,
    *,
    algo: str,
    device: str,
    env: Any | None = None,
    expected_config: Mapping[str, Any] | None = None,
    resource_selection: SB3CheckpointSelection | SB3CheckpointReceipt | None = None,
    receipt_sha256: str | None = None,
    fallback_on_error: bool = False,
    tensorboard_log: str | None = None,
):
    """Load the retained exact ZIP/sidecar through the existing trusted SB3 owner.

    Compatibility inspection, historical overrides, each framework attempt and
    post-load launch manifests consume the same retained bytes, not re-opened
    paths. Optional independent pins select exact resources without granting
    executable trust or endpoint rights. No model/optimizer/replay continuation
    beyond the maintained framework loader is implied. Unpinned callers retain
    the trusted local-artifact contract; launch loads still require the sidecar.
    """
    return _load_sb3_policy(
        model_path, algo=algo, device=device, env=env, expected_config=expected_config,
        resource_selection=resource_selection, receipt_sha256=receipt_sha256,
        fallback_on_error=fallback_on_error, tensorboard_log=tensorboard_log, initialization_target=None,
    )


def _load_sb3_policy(
    model_path: str,
    *,
    algo: str,
    device: str,
    expected_config: Mapping[str, Any] | None,
    resource_selection: SB3CheckpointSelection | SB3CheckpointReceipt | None,
    receipt_sha256: str | None,
    initialization_target: Any | None,
    env: Any | None = None,
    fallback_on_error: bool = False,
    tensorboard_log: str | None = None,
):
    algo_name = str(algo).strip()
    receipt = None
    if receipt_sha256 is not None:
        if resource_selection is not None:
            raise ValueError("sb3.checkpoint.conflicting_selections")
        resource_selection = SB3CheckpointReceipt.read(model_path, sha256=receipt_sha256)
    if type(resource_selection) is SB3CheckpointReceipt:
        # Locked workers receive the parent's detached, pinned receipt. Each
        # actual loader still verifies its own ZIP and sidecar before use.
        receipt = resource_selection
        algo_name = receipt.require_load_algorithm(algo_name)
        resource_selection = receipt.selection
        # Auto selects the actual producer; never retry a different algorithm.
        fallback_on_error = False
    expected_config = None if expected_config is None else deepcopy(expected_config)
    require_sidecar = expected_config is not None and launch_decision_surface_active(expected_config)
    try:
        snapshot = _capture_sb3_checkpoint(
            model_path, selection=resource_selection, require_sidecar=require_sidecar,
        )
    except FileNotFoundError as exc:
        # Preserve the established actionable training migration error. Explicit
        # resource selection keeps its ordinary missing-file error instead.
        if require_sidecar and resource_selection is None:
            raise LaunchDecisionMigrationError(
                f"missing launch-decision checkpoint member: {exc.filename}; "
                "save a maintained compatibility envelope or run a named migration"
            ) from exc
        raise
    sidecar = None
    if require_sidecar:
        _, sidecar = _validated_launch_pair(
            snapshot, expected_config, initialization_target=initialization_target,
        )
        if receipt is not None and sidecar["source_config_fingerprint"] != receipt.source_config_fingerprint:
            raise LaunchDecisionMigrationError("sb3.checkpoint.receipt_configuration_mismatch")
    policy_class = _historical_policy_class_override(snapshot)
    custom_objects = {"policy_class": policy_class} if policy_class is not None else None
    load_options = {"env": env, "device": device, "custom_objects": custom_objects}
    if tensorboard_log is not None:
        load_options["tensorboard_log"] = tensorboard_log
    model = None
    if algo_name in ("auto", "AdaptiveKLPPO", "PPOAdaptiveKL", "PPO_AdaptiveKL"):
        from python.rl.policy_algo.ppo_adaptive_kl import AdaptiveKLPPO

        try:
            with io.BytesIO(snapshot.model.data) as stream:
                model = AdaptiveKLPPO.load(stream, **load_options)
        except Exception:
            if algo_name != "auto" and not fallback_on_error:
                raise
    if model is None:
        from stable_baselines3 import PPO

        with io.BytesIO(snapshot.model.data) as stream:
            model = PPO.load(stream, **load_options)
    if receipt is not None and model.num_timesteps != receipt.num_timesteps:
        raise ValueError("sb3.checkpoint.receipt_steps_mismatch")
    if sidecar is not None:
        _check_loaded_launch_model(model, sidecar, require_owner=True)
    # SB3 restores algorithm attributes, but reconstructs the policy. Only
    # the producer knows whether it actually applied a warmup schedule: auto
    # can also load a plain PPO ZIP as AdaptiveKLPPO.
    if hasattr(model, "_hmoe_applied_progress"):
        progress = model._hmoe_applied_progress
        apply_progress = getattr(model.policy, "set_hmoe_training_progress", None)
        if type(progress) is not float or not math.isfinite(progress) or not callable(apply_progress):
            raise LaunchDecisionMigrationError("invalid checkpoint HMoE training progress")
        apply_progress(progress)
    return model


def initialize_sb3_policy_parameters(
    model: Any,
    model_path: str,
    *,
    algo: str,
    device: str,
    expected_config: Mapping[str, Any] | None = None,
    resource_selection: SB3CheckpointSelection | SB3CheckpointReceipt | None = None,
    receipt_sha256: str | None = None,
) -> None:
    """Import policy weights from one retained checkpoint, not training history.

    The source uses the same trusted loader as resume. Its config fingerprint
    describes the source, not the new run. Launch owner and migration must match.
    The new run keeps its optimizer, counters, replay and hyperparameters.
    Partial parameter import retains SB3's existing-only matching semantics, but
    shape/dtype conflicts are rejected before changing any target parameters.
    This is initialization, not a model or World continuation operation.
    """
    source = _load_sb3_policy(
        model_path, algo=algo, device=device, expected_config=expected_config, initialization_target=model,
        resource_selection=resource_selection, receipt_sha256=receipt_sha256,
    )
    parameters = source.policy.state_dict()
    target = model.policy.state_dict()
    common = parameters.keys() & target.keys()
    if not common:
        raise ValueError("sb3.checkpoint.no_matching_policy_parameters")
    for name in common:
        if parameters[name].shape != target[name].shape or parameters[name].dtype != target[name].dtype:
            raise ValueError(f"sb3.checkpoint.policy_parameter_incompatible: {name}")
    model.set_parameters({"policy": parameters}, exact_match=False, device=device)


__all__ = [
    "LAUNCH_DECISION_CHECKPOINT_SCHEMA_VERSION",
    "LAUNCH_DECISION_SIDECAR_SCHEMA_VERSION",
    "LaunchDecisionMigrationError",
    "build_launch_decision_checkpoint_envelope",
    "inspect_sb3_launch_decision_checkpoint",
    "initialize_sb3_policy_parameters",
    "launch_decision_surface_active",
    "load_sb3_policy",
    "prepare_sb3_checkpoint",
    "launch_decision_config_fingerprint",
    "migrate_launch_decision_checkpoint_envelope",
    "validate_launch_decision_checkpoint_envelope",
    "validate_sb3_checkpoint_against_config",
    "validate_loaded_sb3_launch_decision_checkpoint",
    "write_sb3_launch_decision_sidecar",
]
