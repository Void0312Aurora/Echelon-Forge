"""Retained SB3 ZIP/launch-sidecar bytes at the existing trusted loader owner.

Pins select content, not executable trust, Policy admission or action rights.
There is deliberately no universal checkpoint descriptor or resource manager.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path

from python.composition.byte_facts import RawFileSnapshot, read_raw_file_snapshot
from python.composition.declarations import ContentPin
from python.composition.identity import encode_codepoint_finite_json_bytes, reject_duplicate_json_pairs


_RECEIPT_SCHEMA = "ef.sb3-training-save.v1"
_SAVE_KINDS = ("periodic", "best_ema", "final", "interrupted", "nonfinite_probe_abort")


def _digest(value: str) -> bool:
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _require_pin(pin: ContentPin) -> None:
    if (
        type(pin) is not ContentPin or pin.profile != "raw-file-sha256.v1"
        or not _digest(pin.digest)
    ):
        raise ValueError("sb3.checkpoint.raw_pin_required")


@dataclass(frozen=True)
class SB3CheckpointSelection:
    """Caller-selected exact ZIP and, when consumed, launch-sidecar identities.

    Select these expectations independently of candidate files. A launch-decision
    load requires both pins; a model-only selection never selects a sidecar just
    because a similarly named file exists. These facts do not trust deserialization.
    """

    model_pin: ContentPin
    sidecar_pin: ContentPin | None = None

    def __post_init__(self) -> None:
        _require_pin(self.model_pin)
        if self.sidecar_pin is not None:
            _require_pin(self.sidecar_pin)

    def verify_files(self, model_path: str, *, require_sidecar: bool) -> None:
        """Preflight a worker selection without deserialization or a lease on later reads."""
        _capture_sb3_checkpoint(model_path, selection=self, require_sidecar=require_sidecar)


def require_receipt_sha256(value: str) -> str:
    if not _digest(value):
        raise ValueError("sb3.checkpoint.receipt_pin_required")
    return value


def receipt_path(model_path: str) -> Path:
    return _zip_path(model_path).with_suffix(".checkpoint.json")


@dataclass(frozen=True)
class SB3CheckpointReceipt:
    """Producer facts for a single save, not executable trust or a World checkpoint.

    No member paths are supplied by a receipt. Relocation uses the same local
    ZIP naming rule as a raw selection. The config fingerprint records origin;
    the actual launch owner still checks compatibility against the caller config.
    """

    save_kind: str
    algorithm: str
    num_timesteps: int
    source_config_fingerprint: str
    selection: SB3CheckpointSelection

    def __post_init__(self) -> None:
        if type(self.save_kind) is not str or self.save_kind not in _SAVE_KINDS:
            raise ValueError("sb3.checkpoint.unknown_save_kind")
        if type(self.algorithm) is not str or self.algorithm not in ("PPO", "AdaptiveKLPPO"):
            raise ValueError("sb3.checkpoint.unsupported_receipt_algorithm")
        if type(self.num_timesteps) is not int or self.num_timesteps < 0:
            raise ValueError("sb3.checkpoint.invalid_receipt_steps")
        if not _digest(self.source_config_fingerprint):
            raise ValueError("sb3.checkpoint.invalid_source_config_fingerprint")
        if type(self.selection) is not SB3CheckpointSelection:
            raise TypeError("sb3.checkpoint.selection_invalid")
        self.selection.__post_init__()

    def encode(self) -> bytes:
        return encode_codepoint_finite_json_bytes({"schema_version": _RECEIPT_SCHEMA, **asdict(self)})

    @classmethod
    def read(cls, model_path: str, *, sha256: str) -> SB3CheckpointReceipt:
        """Read only the independently pinned receipt; never open a ZIP here."""
        require_receipt_sha256(sha256)
        snapshot = read_raw_file_snapshot(receipt_path(model_path))
        if snapshot.sha256 != sha256:
            raise ValueError("sb3.checkpoint.receipt_pin_mismatch")
        value = json.loads(snapshot.data, object_pairs_hook=reject_duplicate_json_pairs)
        if (type(value) is not dict or value.get("schema_version") != _RECEIPT_SCHEMA
                or set(value) != {"schema_version", "save_kind", "algorithm", "num_timesteps",
                                 "source_config_fingerprint", "selection"}):
            raise ValueError("sb3.checkpoint.invalid_receipt")
        selected = value["selection"]
        if type(selected) is not dict or set(selected) != {"model_pin", "sidecar_pin"}:
            raise ValueError("sb3.checkpoint.invalid_receipt_selection")

        def pin(row: dict) -> ContentPin:
            if type(row) is not dict or set(row) != {"profile", "digest"}:
                raise ValueError("sb3.checkpoint.invalid_receipt_pin")
            return ContentPin(**row)

        selection = SB3CheckpointSelection(
            pin(selected["model_pin"]),
            None if selected["sidecar_pin"] is None else pin(selected["sidecar_pin"]),
        )
        receipt = cls(value["save_kind"], value["algorithm"], value["num_timesteps"],
                      value["source_config_fingerprint"], selection)
        if receipt.encode() != snapshot.data:
            raise ValueError("sb3.checkpoint.noncanonical_receipt")
        return receipt

    def require_load_algorithm(self, requested: str) -> str:
        self.__post_init__()
        if self.save_kind == "nonfinite_probe_abort":
            raise ValueError("sb3.checkpoint.diagnostic_only")
        if requested in ("PPOAdaptiveKL", "PPO_AdaptiveKL"):
            requested = "AdaptiveKLPPO"
        if requested not in ("auto", self.algorithm):
            raise ValueError("sb3.checkpoint.receipt_algorithm_mismatch")
        return self.algorithm


@dataclass(frozen=True)
class _SB3CheckpointSnapshot:
    model: RawFileSnapshot
    sidecar: RawFileSnapshot | None


def _zip_path(model_path: str) -> Path:
    return Path(model_path if model_path.endswith(".zip") else f"{model_path}.zip")


def _sidecar_path(model_path: str) -> Path:
    return _zip_path(model_path).with_suffix(".launch_decision.json")


def _capture_sb3_checkpoint(
    model_path: str, *, selection: SB3CheckpointSelection | None, require_sidecar: bool,
) -> _SB3CheckpointSnapshot:
    """Read selected files once; all checks and framework attempts use these bytes.

    A ZIP/sidecar pair is not an atomic filesystem transaction. Independent pins
    bind a particular pair; an unpinned legacy launch load still checks its
    retained compatibility/manifests before publishing the loaded model.
    """
    if selection is not None:
        if type(selection) is not SB3CheckpointSelection:
            raise TypeError("sb3.checkpoint.selection_invalid")
        selection.__post_init__()
        if require_sidecar and selection.sidecar_pin is None:
            raise ValueError("sb3.checkpoint.sidecar_pin_required")
        if not require_sidecar and selection.sidecar_pin is not None:
            raise ValueError("sb3.checkpoint.sidecar_requires_launch_config")
    path = _zip_path(model_path)
    model = read_raw_file_snapshot(path)
    sidecar_selected = require_sidecar or (selection is not None and selection.sidecar_pin is not None)
    sidecar = read_raw_file_snapshot(_sidecar_path(model_path)) if sidecar_selected else None
    if selection is not None:
        if model.sha256 != selection.model_pin.digest:
            raise ValueError("sb3.checkpoint.model_pin_mismatch")
        if sidecar is not None and sidecar.sha256 != selection.sidecar_pin.digest:
            raise ValueError("sb3.checkpoint.sidecar_pin_mismatch")
    return _SB3CheckpointSnapshot(model, sidecar)


__all__ = ["SB3CheckpointReceipt", "SB3CheckpointSelection", "receipt_path", "require_receipt_sha256"]
