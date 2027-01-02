"""Source-only tests for checkpoint preparation and launch metadata."""

from __future__ import annotations

import json
from types import SimpleNamespace
import zipfile

import pytest

from python.composition.byte_facts import raw_sha256
from python.composition.declarations import ContentPin
from python.rl import policy_checkpoint as owner
from python.rl.policy_algo.model_contracts import resolve_launch_decision_contract
from python.rl.sb3_checkpoint_resource import SB3CheckpointReceipt, SB3CheckpointSelection, receipt_path


class _Policy:
    def get_launch_decision_owner_contract(self):
        return resolve_launch_decision_contract(_config())

    def state_dict(self):
        return {"weight": 17}

    optimizer = SimpleNamespace(state_dict=lambda: {
        "state": {}, "param_groups": [{"name": "base", "params": [], "lr": 0.001}],
    })


def _model():
    return SimpleNamespace(policy=_Policy(), replay_buffer=None)


def _config():
    return {"hyperparameters": {"policy_kwargs": {
        "hybrid_action_spec": "air_combat_hybrid_v1",
        "launch_decision_mode": "legacy_composed_v0",
        "launch_decision_contract_version": "launch_decision_owner_v1",
    }}}


def _write_pair(tmp_path):
    config = _config()
    path = tmp_path / "model.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("data", json.dumps({"policy_kwargs": config["hyperparameters"]["policy_kwargs"]}))
        archive.writestr("policy.pth", b"inert owner witness, not serialized code")
    model = _model()
    owner.write_sb3_launch_decision_sidecar(
        str(path), model=model, owner_contract=resolve_launch_decision_contract(config),
        source_config_fingerprint=owner.launch_decision_config_fingerprint(config),
    )
    return path, owner._sidecar_path(str(path)), config, model


def _pin(data):
    return ContentPin("raw-file-sha256.v1", raw_sha256(data))


@pytest.mark.parametrize("kind", ["launch", "model_only", "missing_optimizer", "wrong_descriptor"])
def test_training_preparation_returns_selected_members_without_publication(tmp_path, kind):
    model = _model()
    config = _config() if kind != "model_only" else {}
    destination = tmp_path / "unused" / "run.v1.zip"

    def save(stream):
        kwargs = dict(_config()["hyperparameters"]["policy_kwargs"])
        if kind == "wrong_descriptor":
            kwargs["launch_decision_mode"] = "direct_boundary_v1_strict"
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("data", json.dumps({"policy_kwargs": kwargs}))
            archive.writestr("policy.pth", b"policy")
            if kind != "missing_optimizer":
                archive.writestr("policy.optimizer.pth", b"optimizer")

    model.save = save
    if kind in {"wrong_descriptor", "missing_optimizer"}:
        with pytest.raises(ValueError, match="owner contract|invalid_training_archive"):
            owner.prepare_sb3_checkpoint(str(destination), model=model, train_config=config)
    else:
        products, selection = owner.prepare_sb3_checkpoint(str(destination), model=model, train_config=config)
        assert selection.model_pin == _pin(products.pop("run.v1.zip"))
        if kind == "launch":
            assert selection.sidecar_pin == _pin(products.pop("run.v1.launch_decision.json"))
        else:
            assert selection.sidecar_pin is None
        assert not products
    assert not destination.parent.exists()


def test_public_loaded_validation_never_combines_two_sidecar_generations(tmp_path, monkeypatch):
    path, sidecar, config, model = _write_pair(tmp_path)
    first = json.loads(sidecar.read_text())
    second = dict(first, source_config_fingerprint="another run")
    first["state_dict_manifest"] = {}
    sidecar.write_text(json.dumps(first))
    reads = []
    read = type(sidecar).read_bytes

    def observe(file):
        data = read(file)
        if file == sidecar:
            reads.append(data)
            sidecar.write_text(json.dumps(second))
        return data

    monkeypatch.setattr(type(sidecar), "read_bytes", observe)
    with pytest.raises(owner.LaunchDecisionMigrationError, match="state_dict_manifest differs"):
        owner.validate_loaded_sb3_launch_decision_checkpoint(str(path), model=model, expected_config=config)
    assert len(reads) == 1
    with pytest.raises(owner.LaunchDecisionMigrationError, match="source configuration"):
        owner.validate_loaded_sb3_launch_decision_checkpoint(str(path), model=model, expected_config=config)
    assert len(reads) == 2


@pytest.mark.parametrize("pin", [ContentPin("json", "f" * 64), ContentPin("raw-file-sha256.v1", "F" * 64), None, "pin"])
def test_selection_requires_exact_named_raw_byte_profile(pin):
    with pytest.raises(ValueError, match="raw_pin_required"):
        SB3CheckpointSelection(pin)


@pytest.mark.parametrize("edit", ["extra", "missing", "schema", "foreign", "digest", "sidecar", "bool", "duplicate", "padding"])
def test_save_receipt_is_pinned_closed_and_never_a_locator(tmp_path, edit):
    model = str(tmp_path / "version.1.zip")
    receipt = SB3CheckpointReceipt("periodic", "PPO", 2, "1" * 64, SB3CheckpointSelection(_pin(b"body")))
    path = receipt_path(model)
    assert path == tmp_path / "version.1.checkpoint.json"
    path.write_bytes(receipt.encode())
    assert SB3CheckpointReceipt.read(model[:-4], sha256=raw_sha256(receipt.encode())) == receipt
    record = json.loads(receipt.encode())
    if edit == "extra":
        record["model_path"] = "replacement.zip"
    elif edit == "missing":
        del record["selection"]["sidecar_pin"]
    elif edit == "schema":
        record["schema_version"] = "unknown"
    elif edit == "foreign":
        record["selection"]["model_pin"]["profile"] = "logical-json.v1"
    elif edit == "digest":
        record["selection"]["model_pin"]["digest"] = "A" * 64
    elif edit == "sidecar":
        record["selection"]["sidecar_pin"] = {}
    elif edit == "bool":
        record["num_timesteps"] = True
    raw = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
    if edit == "duplicate":
        raw = b'{"save_kind":"final",' + raw[1:]
    elif edit == "padding":
        raw = receipt.encode() + b" "
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        SB3CheckpointReceipt.read(model, sha256=raw_sha256(raw))
    with pytest.raises(ValueError, match="receipt_pin_mismatch"):
        SB3CheckpointReceipt.read(model, sha256=raw_sha256(receipt.encode()))
