"""Source-only real SB3 owner handoff, with inert framework load witnesses.

Actual trained/framework consumption is exercised separately by
test_sb3_checkpoint_loading.py; this file is part of light authoring.
"""

from __future__ import annotations

import io
import json
import sys
from types import ModuleType, SimpleNamespace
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


def _selection(path, sidecar=None):
    return SB3CheckpointSelection(
        _pin(path.read_bytes()), None if sidecar is None else _pin(sidecar.read_bytes()),
    )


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


def _frameworks(monkeypatch, *, ppo, adaptive=None):
    stable = ModuleType("stable_baselines3")
    stable.PPO = SimpleNamespace(load=ppo)
    monkeypatch.setitem(sys.modules, "stable_baselines3", stable)
    custom = ModuleType("python.rl.policy_algo.ppo_adaptive_kl")
    custom.AdaptiveKLPPO = SimpleNamespace(load=ppo if adaptive is None else adaptive)
    monkeypatch.setitem(sys.modules, "python.rl.policy_algo.ppo_adaptive_kl", custom)


def test_selected_pair_is_retained_through_compatibility_load_and_post_validation(tmp_path, monkeypatch):
    path, sidecar, config, model = _write_pair(tmp_path)
    data = path.read_bytes()
    selection = _selection(path, sidecar)
    calls = []

    def load(stream, **kwargs):
        assert type(stream) is io.BytesIO
        calls.append((stream.read(), kwargs))
        path.write_bytes(b"replacement ZIP must not be reopened")
        sidecar.write_text("{}")
        # Original caller dictionaries must not change the admitted invocation.
        config["hyperparameters"]["policy_kwargs"]["launch_decision_mode"] = "auxiliary_only_v1"
        return model

    _frameworks(monkeypatch, ppo=load)
    actual = owner.load_sb3_policy(
        str(path), algo="PPO", device="cpu", expected_config=config, resource_selection=selection,
    )
    assert actual is model
    assert calls == [(data, {"env": None, "device": "cpu", "custom_objects": None})]


def test_auto_fallback_uses_fresh_stream_of_same_bytes_after_consumption_and_replacement(tmp_path, monkeypatch):
    path, _, _, model = _write_pair(tmp_path)
    expected = path.read_bytes()
    seen = []

    def fail(stream, **kwargs):
        seen.append(stream.read())
        path.write_bytes(b"new local model")
        raise ValueError("framework rejected selected bytes")

    def load(stream, **kwargs):
        assert stream.tell() == 0
        seen.append(stream.read())
        return model

    _frameworks(monkeypatch, ppo=load, adaptive=fail)
    assert owner.load_sb3_policy(str(path), algo="auto", device="cpu") is model
    assert seen == [expected, expected]


@pytest.mark.parametrize("issue", [
    "missing-version", "future-version", "missing-manifest", "unknown-field", "owner-extra",
    "owner-coercion", "duplicate-sidecar-key", "duplicate-zip-key", "duplicate-data", "duplicate-policy",
])
def test_launch_pair_requires_unambiguous_versioned_metadata_before_any_load(tmp_path, monkeypatch, issue):
    path, sidecar, config, model = _write_pair(tmp_path)
    body = json.loads(sidecar.read_text())
    if issue == "missing-version":
        del body["checkpoint_schema_version"]
    elif issue == "future-version":
        body["checkpoint_schema_version"] = "launch_decision_checkpoint_v2"
    elif issue == "missing-manifest":
        del body["optimizer_manifest"]
    elif issue == "unknown-field":
        body["required_payloads"] = ["extra.pth"]
    elif issue == "owner-extra":
        body["owner_contract"]["extra_role"] = "new_role"
    elif issue == "owner-coercion":
        assert body["owner_contract"]["explicit_mode"] is True
        body["owner_contract"]["explicit_mode"] = "false"
    elif issue == "duplicate-zip-key":
        with zipfile.ZipFile(path) as archive:
            data = archive.read("data")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("data", b'{"policy_kwargs":{},' + data[1:])
            archive.writestr("policy.pth", b"inert")
    elif issue in ("duplicate-data", "duplicate-policy"):
        member = "data" if issue == "duplicate-data" else "policy.pth"
        with zipfile.ZipFile(path, "a") as archive, pytest.warns(UserWarning, match="Duplicate name"):
            archive.writestr(member, archive.read(member))
    raw = json.dumps(body)
    if issue == "duplicate-sidecar-key":
        raw = '{"checkpoint_schema_version":"other",' + raw[1:]
    sidecar.write_text(raw)
    calls = []

    def load(*args, **kwargs):
        calls.append(args)
        return model

    _frameworks(monkeypatch, ppo=load)
    with pytest.raises(owner.LaunchDecisionMigrationError, match="sidecar|checkpoint"):
        owner.load_sb3_policy(str(path), algo="auto", device="cpu", expected_config=config,
                              resource_selection=_selection(path, sidecar))
    assert not calls


@pytest.mark.parametrize("field", ["group_count", "capacity"])
def test_launch_manifest_scalar_types_are_not_interchangeable(tmp_path, monkeypatch, field):
    path, sidecar, config, model = _write_pair(tmp_path)
    body = json.loads(sidecar.read_text())
    component = "optimizer_manifest" if field == "group_count" else "replay_manifest"
    body[component][field] = bool(body[component][field])
    sidecar.write_text(json.dumps(body))
    _frameworks(monkeypatch, ppo=lambda *args, **kwargs: model)
    with pytest.raises(owner.LaunchDecisionMigrationError, match=component + " differs"):
        owner.load_sb3_policy(str(path), algo="PPO", device="cpu", expected_config=config,
                              resource_selection=_selection(path, sidecar))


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


def test_executing_launch_model_needs_an_effective_owner_even_with_matching_tensors(tmp_path, monkeypatch):
    path, sidecar, config, model = _write_pair(tmp_path)
    model.policy.get_launch_decision_owner_contract = None
    _frameworks(monkeypatch, ppo=lambda *args, **kwargs: model)
    with pytest.raises(owner.LaunchDecisionMigrationError, match="policy owner contract"):
        owner.load_sb3_policy(str(path), algo="PPO", device="cpu", expected_config=config,
                              resource_selection=_selection(path, sidecar))


@pytest.mark.parametrize("failure", ["model_pin", "sidecar_pin", "missing_model", "missing_sidecar", "unpinned_sidecar"])
def test_wrong_or_incomplete_selected_members_fail_before_framework_load(tmp_path, monkeypatch, failure):
    path, sidecar, config, _ = _write_pair(tmp_path)
    selection = _selection(path, sidecar)
    if failure == "model_pin":
        path.write_bytes(path.read_bytes() + b"changed")
    elif failure == "sidecar_pin":
        sidecar.write_text("{}")
    elif failure == "missing_model":
        path.unlink()
    elif failure == "missing_sidecar":
        sidecar.unlink()
    else:
        selection = _selection(path)

    def no_load(*args, **kwargs):
        pytest.fail("invalid selected resource reached framework loader")

    _frameworks(monkeypatch, ppo=no_load)
    with pytest.raises((ValueError, FileNotFoundError), match="sb3.checkpoint|No such file|找不到"):
        owner.load_sb3_policy(
            str(path), algo="PPO", device="cpu", expected_config=config, resource_selection=selection,
        )


def test_valid_pins_do_not_replace_owner_compatibility_or_post_load_manifest_checks(tmp_path, monkeypatch):
    path, sidecar, config, model = _write_pair(tmp_path)
    body = json.loads(sidecar.read_text())
    body["owner_contract"]["mode"] = "auxiliary_only_v1"
    sidecar.write_text(json.dumps(body))

    def no_load(*args, **kwargs):
        pytest.fail("incompatible resource reached executable loader")

    _frameworks(monkeypatch, ppo=no_load)
    with pytest.raises(owner.LaunchDecisionMigrationError, match="contract|sidecar"):
        owner.load_sb3_policy(
            str(path), algo="PPO", device="cpu", expected_config=config,
            resource_selection=_selection(path, sidecar),
        )
    path, sidecar, config, model = _write_pair(tmp_path)
    body = json.loads(sidecar.read_text())
    body["state_dict_manifest"]["weight"]["content_fingerprint"] = "changed"
    sidecar.write_text(json.dumps(body))
    _frameworks(monkeypatch, ppo=lambda *a, **kw: model)
    with pytest.raises(owner.LaunchDecisionMigrationError, match="state_dict_manifest differs"):
        owner.load_sb3_policy(
            str(path), algo="PPO", device="cpu", expected_config=config,
            resource_selection=_selection(path, sidecar),
        )


@pytest.mark.parametrize("allow_fallback", [False, True])
def test_named_algorithm_never_silently_changes_unless_existing_fallback_is_selected(tmp_path, monkeypatch, allow_fallback):
    path, _, _, model = _write_pair(tmp_path)

    def fail(*args, **kwargs):
        raise ValueError("named framework failure")

    _frameworks(monkeypatch, ppo=lambda *a, **kw: model, adaptive=fail)
    if allow_fallback:
        assert owner.load_sb3_policy(
            str(path), algo="AdaptiveKLPPO", device="cpu", fallback_on_error=True,
        ) is model
    else:
        with pytest.raises(ValueError, match="named framework failure"):
            owner.load_sb3_policy(str(path), algo="AdaptiveKLPPO", device="cpu")


def test_nonlaunch_legacy_selection_ignores_unconsumed_sidecar_and_missing_validation_stays_noop(tmp_path, monkeypatch):
    path, sidecar, config, model = _write_pair(tmp_path)
    sidecar.write_text("not a launch sidecar")
    _frameworks(monkeypatch, ppo=lambda *a, **kw: model)
    assert owner.load_sb3_policy(str(path)[:-4], algo="PPO", device="cpu", expected_config={}) is model
    assert owner.validate_sb3_checkpoint_against_config("absent.zip", {})["skipped"] is True


@pytest.mark.parametrize("pin", [ContentPin("json", "f" * 64), ContentPin("raw-file-sha256.v1", "F" * 64), None, "pin"])
def test_selection_requires_exact_named_raw_byte_profile(pin):
    with pytest.raises(ValueError, match="raw_pin_required"):
        SB3CheckpointSelection(pin)


def test_provider_forwards_resolved_resource_selection_to_existing_owner(tmp_path, monkeypatch):
    from python.rl.runtime.simulation_provider import load_execution_policy

    path, sidecar, config, model = _write_pair(tmp_path)
    selection = _selection(path, sidecar)
    seen = []

    def load(stream, **kwargs):
        seen.append(stream.read())
        return model

    _frameworks(monkeypatch, ppo=load)
    assert load_execution_policy(
        str(path), algo_name="PPO", resource_selection=selection, expected_config=config,
    ) is model
    assert seen == [path.read_bytes()]


def test_selected_sidecar_requires_its_actual_owner_compatibility_config(tmp_path, monkeypatch):
    path, sidecar, _, _ = _write_pair(tmp_path)

    def no_load(*args, **kwargs):
        pytest.fail("unused selected sidecar reached loader")

    _frameworks(monkeypatch, ppo=no_load)
    with pytest.raises(ValueError, match="sidecar_requires_launch_config"):
        owner.load_sb3_policy(
            str(path), algo="PPO", device="cpu", resource_selection=_selection(path, sidecar),
        )


@pytest.mark.parametrize("member", ["model", "sidecar"])
def test_missing_unpinned_launch_member_preserves_training_migration_error(tmp_path, monkeypatch, member):
    path, sidecar, config, _ = _write_pair(tmp_path)
    (path if member == "model" else sidecar).unlink()

    def no_load(*args, **kwargs):
        pytest.fail("missing launch resource reached executable loader")

    _frameworks(monkeypatch, ppo=no_load)
    with pytest.raises(owner.LaunchDecisionMigrationError, match="missing launch-decision checkpoint member"):
        owner.load_sb3_policy(str(path), algo="PPO", device="cpu", expected_config=config)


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


def test_receipt_selection_checks_pair_and_algorithm_before_deserializing(tmp_path, monkeypatch):
    path, sidecar, config, _ = _write_pair(tmp_path)
    selected = _selection(path, sidecar)
    declaration = SB3CheckpointReceipt("final", "AdaptiveKLPPO", 8,
                                       owner.launch_decision_config_fingerprint(config), selected)
    raw = declaration.encode()
    receipt_path(str(path)).write_bytes(raw)
    pin = raw_sha256(raw)
    _frameworks(monkeypatch, ppo=lambda *a, **kw: pytest.fail("must not deserialize"))
    options = dict(device="cpu", receipt_sha256=pin)
    with pytest.raises(ValueError, match="receipt_algorithm_mismatch"):
        owner.load_sb3_policy(str(path), algo="PPO", **options)
    with pytest.raises(ValueError, match="conflicting_selections"):
        owner.load_sb3_policy(str(path), algo="auto", resource_selection=selected, **options)
    with pytest.raises(ValueError, match="sidecar_requires_launch_config"):
        owner.load_sb3_policy(str(path), algo="auto", **options)
    sidecar.write_bytes(sidecar.read_bytes() + b" ")
    with pytest.raises(ValueError, match="sidecar_pin_mismatch"):
        owner.load_sb3_policy(str(path), algo="auto", expected_config=config, **options)
