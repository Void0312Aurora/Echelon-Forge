"""Independent static handoff of an ordinary inert resource's exact bytes."""

from __future__ import annotations

import copy
from dataclasses import replace
import hashlib
import json
import pickle
import subprocess
import sys
from pathlib import Path

import pytest

from python.composition.declarations import ContentPin, DeclarationKey
from python.tasking_contracts import policy as owner
from python.tasking_contracts import policy_checkpoint_resource as resources
from python.tasking_contracts.common.decision_runtime import (
    DecisionRuntimeAgent,
    DecisionRuntimeAgentSpec,
    DecisionRuntimeMemberReferenceError,
    DecisionRuntimeRoster,
)
from python.tasking_contracts.policy import (
    ActionContract,
    AgentBinding,
    ObservationContract,
    PolicyAdmission,
    PolicyCheckpoint,
    PolicyCheckpointLoadError,
    PolicyDescriptor,
    PolicyRuntimeBinding,
    admit_policy,
)
from python.tasking_contracts.policy_checkpoint_resource import (
    RAW_FILE_PROFILE,
    read_pinned_checkpoint_descriptor,
    verify_checkpoint_resource,
)
from tools.maintenance import policy_checkpoint_resource as maintenance


ROOT = Path(__file__).resolve().parents[3]
OPAQUE = b"ordinary laboratory record\n"


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _metadata() -> PolicyCheckpoint:
    return PolicyCheckpoint(
        checkpoint_ref="artifact://laboratory/record",
        artifact_sha256=_sha(OPAQUE),
        policy_id="ordinary-record",
        policy_version="1",
        observation_view_ref="record-view",
        observation_major=1,
        observation_minor=0,
        action_interface_ref="record-interface",
        action_major=1,
        action_minor=0,
        owner_ref="laboratory-record-owner",
    )


def _encode(fields: dict) -> bytes:
    return json.dumps(fields, sort_keys=True).encode("utf-8")


def _pin(raw: bytes) -> ContentPin:
    return ContentPin(RAW_FILE_PROFILE, _sha(raw))


def test_static_resource_import_preserves_public_checkpoint_contract() -> None:
    # Import the static owner in a fresh interpreter, independent of the runtime.
    result = subprocess.run(
        [sys.executable, "-S", "-B", "-c", """
import sys
from python.tasking_contracts import policy_checkpoint_resource as resources
assert "python.tasking_contracts.policy" not in sys.modules
from python.tasking_contracts import policy
assert policy.PolicyCheckpoint is resources.PolicyCheckpoint
assert policy.PolicyCheckpointLoadError is resources.PolicyCheckpointLoadError
assert policy.CHECKPOINT_SCHEMA_VERSION == resources.CHECKPOINT_SCHEMA_VERSION
"""],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr


def test_static_handoff_matches_independent_descriptor_and_keeps_verified_bytes() -> None:
    expected = _metadata()
    selected = _encode(expected.as_dict())
    # A different raw descriptor spelling is selected independently of the
    # expected metadata object; the byte pin and typed equality are separate.
    other_spelling = json.dumps(expected.as_dict(), indent=2).encode("utf-8")
    assert _pin(selected) != _pin(other_spelling)
    original = bytearray(OPAQUE)
    resource = verify_checkpoint_resource(
        selected, memoryview(original), expected_descriptor_pin=_pin(selected),
        expected_metadata=expected,
    )
    original[0] = ord("X")
    assert resource.data == OPAQUE and type(resource.data) is bytes
    assert resource.descriptor == expected
    assert type(resource.descriptor) is PolicyCheckpoint
    assert resource.descriptor_pin == _pin(selected)
    assert resource.descriptor_bytes is selected
    assert resource.declaration.key == DeclarationKey(
        "policy.checkpoint", expected.checkpoint_ref, expected.policy_version
    )
    assert resource.declaration.owner_ref == expected.owner_ref
    assert resource.declaration.kind == "static.checkpoint_resource"
    assert resource.declaration.content_pin == _pin(OPAQUE)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("checkpoint_ref", "artifact://laboratory/other"),
        ("owner_ref", "another-laboratory-owner"),
        ("policy_version", "2"),
        ("observation_minor", 1),
        ("action_interface_ref", "other-record-interface"),
        ("artifact_sha256", _sha(b"different ordinary bytes")),
    ],
)
def test_static_handoff_refuses_exact_metadata_mismatch(field: str, value: object) -> None:
    expected = _metadata()
    fields = expected.as_dict()
    fields[field] = value
    selected = _encode(fields)
    with pytest.raises(ValueError, match=rf"^policy\.checkpoint_static_metadata_mismatch:{field}$"):
        verify_checkpoint_resource(
            selected, OPAQUE, expected_descriptor_pin=_pin(selected), expected_metadata=expected
        )


def test_static_handoff_refuses_descriptor_pin_before_parsing() -> None:
    expected = _metadata()
    selected = _encode(expected.as_dict())
    with pytest.raises(ValueError, match=r"^policy\.checkpoint_static_descriptor_pin_mismatch$"):
        read_pinned_checkpoint_descriptor(b"not JSON", expected_pin=_pin(selected))
    with pytest.raises(
        ValueError, match=r"^policy\.checkpoint_static_descriptor_pin_profile_invalid$"
    ):
        read_pinned_checkpoint_descriptor(
            selected, expected_pin=ContentPin("other.v1", _sha(selected))
        )


def test_static_handoff_requires_independent_typed_expected_metadata() -> None:
    selected = _encode(_metadata().as_dict())
    with pytest.raises(ValueError, match=r"^policy\.checkpoint_static_expected_metadata_invalid$"):
        verify_checkpoint_resource(
            selected, OPAQUE, expected_descriptor_pin=_pin(selected), expected_metadata=None
        )


@pytest.mark.parametrize("raw", [b"\xff", b'{"owner_ref":"first","owner_ref":"second"}', b"{"])
def test_static_handoff_rejects_invalid_json_even_when_pinned(raw: bytes) -> None:
    with pytest.raises(ValueError, match=r"^policy\.checkpoint_static_descriptor_json_invalid$"):
        read_pinned_checkpoint_descriptor(raw, expected_pin=_pin(raw))


def test_static_handoff_refuses_unsupported_descriptor_shape_and_changed_body() -> None:
    expected = _metadata()
    fields = expected.as_dict()
    del fields["schema_version"]
    incomplete = _encode(fields)
    with pytest.raises(ValueError, match=r"^policy\.checkpoint_metadata_fields_invalid:"):
        read_pinned_checkpoint_descriptor(incomplete, expected_pin=_pin(incomplete))
    selected = _encode(expected.as_dict())
    with pytest.raises(PolicyCheckpointLoadError, match=r"^policy\.checkpoint_artifact_digest_mismatch:"):
        verify_checkpoint_resource(
            selected, b"different ordinary bytes",
            expected_descriptor_pin=_pin(selected), expected_metadata=expected,
        )


def _run_cli(
    tmp_path: Path, descriptor: bytes, expected: bytes, body: bytes, *,
    descriptor_sha: str | None = None, expected_sha: str | None = None,
    verified_out: Path | None = None,
) -> subprocess.CompletedProcess:
    manifest = tmp_path / "candidate.json"
    expectation = tmp_path / "expected.json"
    asset = tmp_path / "record.bin"
    inputs = {manifest: descriptor, expectation: expected, asset: body}
    for path, raw in inputs.items():
        path.write_bytes(raw)
    command = [
        sys.executable, "-S", "-B", "-m", "tools.maintenance.policy_checkpoint_resource",
        "--descriptor", str(manifest), "--descriptor-sha256",
        _sha(descriptor) if descriptor_sha is None else descriptor_sha,
        "--expected-metadata", str(expectation), "--expected-metadata-sha256",
        _sha(expected) if expected_sha is None else expected_sha, "--artifact", str(asset),
    ]
    if verified_out is not None:
        command.extend(("--verified-out", str(verified_out)))
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    assert all(path.read_bytes() == raw for path, raw in inputs.items())
    return result


def test_real_maintenance_command_reads_pinned_inert_asset(tmp_path: Path) -> None:
    fields = _metadata().as_dict()
    descriptor = _encode(fields)
    expectation = json.dumps(fields, indent=2).encode("utf-8")
    result = _run_cli(tmp_path, descriptor, expectation, OPAQUE)
    assert result.returncode == 0, result.stderr
    receipt = json.loads(result.stdout)
    assert set(receipt) == {
        "status", "key", "kind", "owner_ref", "descriptor_sha256", "expected_metadata_sha256",
        "artifact",
    }
    assert receipt["status"] == "verified_static_bytes"
    assert receipt["descriptor_sha256"] == _sha(descriptor)
    assert receipt["expected_metadata_sha256"] == _sha(expectation)
    assert receipt["artifact"] == {
        "profile": RAW_FILE_PROFILE, "sha256": _sha(OPAQUE), "size_bytes": len(OPAQUE)
    }
    assert OPAQUE.decode().strip() not in result.stdout
    assert {path.name for path in tmp_path.iterdir()} == {
        "candidate.json", "expected.json", "record.bin"
    }


def test_real_maintenance_command_refuses_wrong_expected_pin_without_report(tmp_path: Path) -> None:
    fields = _metadata().as_dict()
    descriptor = _encode(fields)
    result = _run_cli(tmp_path, descriptor, descriptor, OPAQUE, expected_sha="0" * 64)
    assert result.returncode == 1 and not result.stdout
    assert "policy.checkpoint_static_descriptor_pin_mismatch" in result.stderr


def test_real_maintenance_command_refuses_inconsistent_metadata_without_report(tmp_path: Path) -> None:
    fields = _metadata().as_dict()
    expectation = _encode(fields)
    fields["owner_ref"] = "another-laboratory-owner"
    result = _run_cli(tmp_path, _encode(fields), expectation, OPAQUE)
    assert result.returncode == 1 and not result.stdout
    assert "policy.checkpoint_static_metadata_mismatch:owner_ref" in result.stderr


def test_real_maintenance_command_refuses_changed_inert_asset_without_report(tmp_path: Path) -> None:
    descriptor = _encode(_metadata().as_dict())
    result = _run_cli(tmp_path, descriptor, descriptor, b"different ordinary bytes")
    assert result.returncode == 1 and not result.stdout
    assert "policy.checkpoint_artifact_digest_mismatch" in result.stderr


def test_actual_publication_copies_exact_original_descriptor_and_resource(tmp_path: Path) -> None:
    fields = _metadata().as_dict()
    candidate = json.dumps(fields, indent=2).encode("utf-8") + b"\n"
    expectation = _encode(fields)
    out = tmp_path / "verified"
    result = _run_cli(tmp_path, candidate, expectation, OPAQUE, verified_out=out)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] == "published_verified_static_bytes"
    assert {path.name for path in out.iterdir()} == {"descriptor.json", "resource.bin"}
    assert (out / "descriptor.json").read_bytes() == candidate
    assert (out / "resource.bin").read_bytes() == OPAQUE
    assert json.loads(result.stdout)["descriptor_sha256"] == _sha(candidate)


def test_publication_retains_verified_bytes_without_rereading_paths(tmp_path: Path) -> None:
    expected = _metadata()
    selected = _encode(expected.as_dict())
    source = tmp_path / "candidate.json"
    expectation = tmp_path / "expected.json"
    asset = tmp_path / "record.bin"
    source.write_bytes(selected)
    expectation.write_bytes(selected)
    asset.write_bytes(OPAQUE)
    resource = verify_checkpoint_resource(
        source.read_bytes(), asset.read_bytes(), expected_descriptor_pin=_pin(selected),
        expected_metadata=expected,
    )
    source.write_bytes(b"later ordinary descriptor content")
    asset.write_bytes(b"later ordinary asset content")
    out = tmp_path / "verified"
    maintenance._publish_verified_resource(out, resource, inputs=(source, expectation, asset))
    assert (out / "descriptor.json").read_bytes() == selected
    assert (out / "resource.bin").read_bytes() == OPAQUE


@pytest.mark.parametrize("bad_input", ["descriptor", "metadata", "body"])
def test_publication_does_not_create_output_on_failed_verification(
    tmp_path: Path, bad_input: str
) -> None:
    fields = _metadata().as_dict()
    expectation = _encode(fields)
    candidate = expectation
    kwargs = {}
    body = OPAQUE
    if bad_input == "descriptor":
        kwargs["descriptor_sha"] = "0" * 64
    elif bad_input == "metadata":
        fields["owner_ref"] = "another-laboratory-owner"
        candidate = _encode(fields)
    else:
        body = b"changed opaque record"
    out = tmp_path / "verified"
    result = _run_cli(tmp_path, candidate, expectation, body, verified_out=out, **kwargs)
    assert result.returncode == 1 and not result.stdout
    assert not out.exists()


def test_publication_rejects_existing_output_without_touching_any_files(tmp_path: Path) -> None:
    out = tmp_path / "verified"
    out.mkdir()
    existing = out / "keep.bin"
    existing.write_bytes(b"existing independent record")
    descriptor = _encode(_metadata().as_dict())
    result = _run_cli(tmp_path, descriptor, descriptor, OPAQUE, verified_out=out)
    assert result.returncode == 1 and not result.stdout
    assert "output must be a new directory" in result.stderr
    assert {path.name for path in out.iterdir()} == {"keep.bin"}
    assert existing.read_bytes() == b"existing independent record"


def test_publication_rejects_a_selected_input_as_output(tmp_path: Path) -> None:
    descriptor = _encode(_metadata().as_dict())
    result = _run_cli(
        tmp_path, descriptor, descriptor, OPAQUE, verified_out=tmp_path / "candidate.json"
    )
    assert result.returncode == 1 and not result.stdout
    assert "output must be a new directory" in result.stderr


def test_publication_reports_no_success_if_staged_opaque_body_differs(tmp_path, monkeypatch, capsys):
    descriptor, expected, body = (tmp_path / name for name in ("candidate", "expected", "body"))
    metadata = _encode(_metadata().as_dict())
    descriptor.write_bytes(metadata)
    expected.write_bytes(metadata)
    body.write_bytes(OPAQUE)
    out = tmp_path / "verified"
    args = ["--descriptor", str(descriptor), "--descriptor-sha256", _sha(metadata),
            "--expected-metadata", str(expected), "--expected-metadata-sha256", _sha(metadata),
            "--artifact", str(body), "--verified-out", str(out)]
    write = Path.write_bytes

    def damage_body(path, raw):
        return write(path, b"!" + raw[1:] if path.name == "resource.bin" else raw)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "write_bytes", damage_body)
        assert maintenance.main(args) == 1
    report = capsys.readouterr()
    assert not report.out and "resource.bin" in report.err
    assert set(tmp_path.iterdir()) == {descriptor, expected, body}
    assert body.read_bytes() == OPAQUE
    assert maintenance.main(args) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "published_verified_static_bytes"
    assert (out / "resource.bin").read_bytes() == OPAQUE


def _owner_policy(*, checkpoint: PolicyCheckpoint | None) -> PolicyDescriptor:
    return PolicyDescriptor(
        "ordinary-record",
        "1",
        ObservationContract("record-view", 1, 0),
        ActionContract("record-interface", 1, 0, 1, "record-read"),
        checkpoint=checkpoint,
    )


def _owner_binding() -> AgentBinding:
    return AgentBinding(
        "record-reader", frozenset({"agent_observation"}),
        frozenset({"record-interface"}), frozenset({"record-read"}),
    )


def _owner_admission(policy: PolicyDescriptor, binding: AgentBinding) -> PolicyAdmission:
    admission = admit_policy(
        policy, binding, field_catalogue={}, observation_version=(1, 0),
        action_versions={"record-interface": (1, 0)},
        action_dimensions={"record-interface": 1}, checkpoint=policy.checkpoint,
    )
    assert admission.admitted
    return admission


class _InertRecordOwner:
    def __init__(self, events, *, raise_close=False):
        self.events = events
        self.raise_close = raise_close

    def reset(self, *, context):
        self.events.append(("reset", context))

    def decide(self, *, observation, context, dt):
        self.events.append("read")
        return (0,)

    def close(self):
        self.events.append("close")
        if self.raise_close:
            raise RuntimeError("record close failed")


def _runtime_inputs():
    checkpoint = _metadata()
    policy = _owner_policy(checkpoint=checkpoint)
    binding = _owner_binding()
    raw = _encode(checkpoint.as_dict())
    pin = _pin(raw)
    resource = verify_checkpoint_resource(
        raw, OPAQUE, expected_descriptor_pin=pin, expected_metadata=checkpoint
    )
    return policy, _owner_admission(policy, binding), binding, pin, resource


def test_descriptor_snapshot_uses_the_selected_buffer_for_parse_and_retention():
    calls = []

    class TaggedDescriptor(bytes):
        def decode(self, *args, **kwargs):
            calls.append("decode")
            return super().decode(*args, **kwargs)

    expected = _metadata()
    raw = _encode(expected.as_dict())
    tagged = TaggedDescriptor(raw)
    pin = _pin(raw)
    assert read_pinned_checkpoint_descriptor(tagged, expected_pin=pin) == expected
    resource = verify_checkpoint_resource(
        tagged, OPAQUE, expected_descriptor_pin=pin, expected_metadata=expected,
    )
    assert not calls
    assert type(resource.descriptor_bytes) is bytes and resource.descriptor_bytes == raw
    assert resource.descriptor == expected
    with pytest.raises(ValueError, match="checkpoint_static_descriptor_bytes_invalid"):
        read_pinned_checkpoint_descriptor(bytearray(raw), expected_pin=pin)


@pytest.mark.parametrize("base", [bytes, bytearray])
def test_artifact_snapshot_reaches_loader_as_buffer_not_custom_serialization(base):
    calls = []

    class FormattedRecord(base):
        def __bytes__(self):
            calls.append("format")
            return b"formatted: " + memoryview(self).tobytes()

    policy, admission, binding, pin, original = _runtime_inputs()
    artifact = FormattedRecord(OPAQUE)
    resource = verify_checkpoint_resource(
        original.descriptor_bytes, artifact, expected_descriptor_pin=pin,
        expected_metadata=policy.checkpoint,
    )
    if base is bytearray:
        artifact.clear()
    assert resource == original and type(resource.data) is bytes

    def load(data):
        assert type(data) is bytes
        calls.append(data)
        return _InertRecordOwner(calls)

    runtime = PolicyRuntimeBinding.from_checkpoint_resource(
        policy, admission, resource, expected_descriptor_pin=pin, expected_binding=binding,
        owner_loader=load, bounds=((0, 1),), timing="window",
    )
    try:
        assert calls == [OPAQUE]
    finally:
        runtime.close()


def test_actual_owner_consumes_resource_after_common_gate_and_exact_verification(monkeypatch):
    policy, admission, binding, pin, resource = _runtime_inputs()
    events = []
    validate_inputs = PolicyRuntimeBinding._validate_binding_inputs
    verify_resource = resources.verify_checkpoint_resource
    existing_loader = owner.load_policy_checkpoint

    def validate(*args, **kwargs):
        events.append("binding")
        return validate_inputs(*args, **kwargs)

    def verify(*args, **kwargs):
        events.append("resource")
        return verify_resource(*args, **kwargs)

    def load(*args, **kwargs):
        events.append("checkpoint")
        return existing_loader(*args, **kwargs)

    def load_owner(value):
        assert type(value) is bytes and value == OPAQUE
        events.append("owner")
        return _InertRecordOwner(events)

    monkeypatch.setattr(PolicyRuntimeBinding, "_validate_binding_inputs", staticmethod(validate))
    monkeypatch.setattr(resources, "verify_checkpoint_resource", verify)
    monkeypatch.setattr(owner, "load_policy_checkpoint", load)
    runtime = PolicyRuntimeBinding.from_checkpoint_resource(
        policy, admission, resource, expected_descriptor_pin=pin, expected_binding=binding,
        owner_loader=load_owner, bounds=((0, 1),), timing="window",
    )
    assert events == ["binding", "resource", "checkpoint", "owner"]
    assert runtime.policy is policy and runtime.admission is admission
    assert runtime.checkpoint_resource_pin == pin and not runtime.closed
    runtime.validate_agent_binding(role_id="record-reader", authority_scope="record-read")
    runtime.reset(context={"record": 1})
    runtime.close()
    runtime.close()
    assert runtime.closed
    assert events == ["binding", "resource", "checkpoint", "owner", ("reset", {"record": 1}), "close"]


@pytest.mark.parametrize(
    ("case", "diagnostic"),
    [
        ("forged_admission", "runtime_binding_admission_not_owner_validated"),
        ("stale_admission", "runtime_binding_policy_mismatch"),
        ("missing_checkpoint", "checkpoint_required_for_artifact_binding"),
        ("wrong_role", "owner_binding_mismatch"),
        ("wrong_scope", "owner_binding_mismatch"),
        ("wrong_timing", "action_timing_mismatch"),
        ("wrong_bounds", "action_dimension_mismatch"),
        ("wrong_pin", "descriptor_pin_mismatch"),
        ("wrong_profile", "descriptor_pin_profile_invalid"),
        ("wrong_resource_pin", "checkpoint_resource_value_mismatch"),
        ("wrong_resource_owner", "checkpoint_resource_value_mismatch"),
        ("wrong_kind", "checkpoint_resource_value_mismatch"),
        ("wrong_key", "checkpoint_resource_value_mismatch"),
        ("wrong_ordinal", "checkpoint_resource_value_mismatch"),
        ("wrong_content_pin", "checkpoint_resource_value_mismatch"),
        ("wrong_resource_descriptor", "checkpoint_resource_value_mismatch"),
        ("changed_bytes", "checkpoint_artifact_digest_mismatch"),
        ("mutable_bytes", "checkpoint_resource_value_invalid"),
        ("other_selected_owner", "checkpoint_static_metadata_mismatch:owner_ref"),
        ("other_selected_version", "checkpoint_static_metadata_mismatch:policy_version"),
        ("other_selected_contract", "checkpoint_static_metadata_mismatch:observation_major"),
    ],
)
def test_actual_owner_rejects_inconsistent_resources_before_both_loader_seams(
    monkeypatch, case, diagnostic
):
    policy, admission, binding, pin, resource = _runtime_inputs()
    bounds = ((0, 1),)
    timing = "window"
    if case == "forged_admission":
        admission = PolicyAdmission(
            True, policy.policy_id, (), checkpoint=policy.checkpoint
        )
    elif case == "stale_admission":
        policy = replace(policy, stateful=True)
    elif case == "missing_checkpoint":
        policy = _owner_policy(checkpoint=None)
        admission = _owner_admission(policy, binding)
    elif case == "wrong_role":
        binding = replace(binding, role_id="other-reader")
    elif case == "wrong_scope":
        binding = replace(binding, allowed_authority_scopes=frozenset({"other-read"}))
    elif case == "wrong_timing":
        timing = "other"
    elif case == "wrong_bounds":
        bounds = ()
    elif case == "wrong_pin":
        # Same typed metadata, different raw spelling, not the selected bytes.
        pin = _pin(json.dumps(policy.checkpoint.as_dict(), indent=2).encode())
    elif case == "wrong_profile":
        pin = ContentPin("other.v1", pin.digest)
    elif case == "wrong_resource_pin":
        resource = replace(resource, descriptor_pin=_pin(b"wrong descriptor"))
    elif case == "wrong_resource_owner":
        resource = replace(
            resource, declaration=replace(resource.declaration, owner_ref="another-owner")
        )
    elif case == "wrong_kind":
        resource = replace(
            resource, declaration=replace(resource.declaration, kind="other-resource")
        )
    elif case == "wrong_key":
        resource = replace(
            resource, declaration=replace(
                resource.declaration, key=replace(resource.declaration.key, exact_version="2")
            )
        )
    elif case == "wrong_ordinal":
        resource = replace(resource, declaration=replace(resource.declaration, payload_index=1))
    elif case == "wrong_content_pin":
        resource = replace(
            resource, declaration=replace(resource.declaration, content_pin=_pin(b"other body"))
        )
    elif case == "wrong_resource_descriptor":
        resource = replace(
            resource, descriptor=replace(resource.descriptor, owner_ref="another-owner")
        )
    elif case == "changed_bytes":
        resource = replace(resource, data=b"changed bytes")
    elif case == "mutable_bytes":
        resource = replace(resource, data=bytearray(OPAQUE))
    else:
        # Internally consistent, independently pinned resource for a different
        # contract is still not the resource of the admitted owner.
        field, value = {
            "other_selected_owner": ("owner_ref", "another-owner"),
            "other_selected_version": ("policy_version", "2"),
            "other_selected_contract": ("observation_major", 2),
        }[case]
        other_checkpoint = replace(policy.checkpoint, **{field: value})
        other_raw = _encode(other_checkpoint.as_dict())
        pin = _pin(other_raw)
        resource = verify_checkpoint_resource(
            other_raw, OPAQUE, expected_descriptor_pin=pin, expected_metadata=other_checkpoint
        )

    def no_load(*args, **kwargs):
        pytest.fail("loader must not run")

    monkeypatch.setattr(owner, "load_policy_checkpoint", no_load)
    if case in {
        "forged_admission", "stale_admission", "missing_checkpoint", "wrong_role",
        "wrong_scope", "wrong_timing", "wrong_bounds",
    }:
        monkeypatch.setattr(resources, "verify_checkpoint_resource", no_load)
    with pytest.raises(ValueError, match=diagnostic):
        PolicyRuntimeBinding.from_checkpoint_resource(
            policy, admission, resource, expected_descriptor_pin=pin, expected_binding=binding,
            owner_loader=no_load, bounds=bounds, timing=timing,
        )


@pytest.mark.parametrize("entry", ["direct", "artifact", "resource"])
@pytest.mark.parametrize("raise_close", [False, True])
def test_owner_binding_lifecycle_is_terminal_and_nontransferable(entry, raise_close):
    policy, admission, binding, pin, resource = _runtime_inputs()
    events = []
    model = _InertRecordOwner(events, raise_close=raise_close)
    kwargs = dict(bounds=((0, 1),), timing="window")
    if entry == "resource":
        runtime = PolicyRuntimeBinding.from_checkpoint_resource(
            policy, admission, resource, expected_descriptor_pin=pin, expected_binding=binding,
            owner_loader=lambda _: model, **kwargs,
        )
    elif entry == "artifact":
        runtime = PolicyRuntimeBinding.from_checkpoint_artifact(
            policy, admission, OPAQUE, owner_loader=lambda _: model, **kwargs,
        )
    else:
        runtime = PolicyRuntimeBinding(policy, admission, model, **kwargs)
    assert runtime.checkpoint_resource_pin == (pin if entry == "resource" else None)
    for name, value in (
        ("policy", replace(policy, stateful=True)),
        ("admission", replace(admission, admitted=False)),
        ("model", _InertRecordOwner(events)),
        ("checkpoint_resource_pin", _pin(b"other")),
        ("closed", True),
    ):
        with pytest.raises(AttributeError):
            setattr(runtime, name, value)
    with pytest.raises(TypeError, match="not_copyable"):
        copy.copy(runtime)
    with pytest.raises(TypeError, match="not_copyable"):
        copy.deepcopy(runtime)
    with pytest.raises(TypeError, match="not_transferable"):
        pickle.dumps(runtime)
    for role, scope in (("other-reader", "record-read"), ("record-reader", "other-read")):
        with pytest.raises(ValueError, match="runtime_binding_owner"):
            runtime.validate_agent_binding(role_id=role, authority_scope=scope)
    runtime.reset(context={"record": 1})
    runtime.reset(context={"record": 2})
    if raise_close:
        with pytest.raises(RuntimeError, match="record close failed"):
            runtime.close()
    else:
        runtime.close()
    assert runtime.closed
    runtime.close()
    with pytest.raises(RuntimeError, match="runtime_binding_closed"):
        runtime.reset(context={})
    with pytest.raises(RuntimeError, match="runtime_binding_closed"):
        runtime.decide(observation={}, context={}, dt=0)
    with pytest.raises(RuntimeError, match="runtime_binding_closed"):
        runtime.validate_agent_binding(role_id="record-reader", authority_scope="record-read")
    assert events == [("reset", {"record": 1}), ("reset", {"record": 2}), "close"]

@pytest.mark.parametrize("case", ["noncallable", "raises", "wrong_protocol"])
def test_resource_owner_loading_reuses_existing_failure_contract(case):
    policy, admission, binding, pin, resource = _runtime_inputs()
    events = []
    original = RuntimeError("record open failed")

    def load(value):
        events.append(value)
        if case == "raises":
            raise original
        return object()

    loader = None if case == "noncallable" else load
    error = {
        "noncallable": (TypeError, "owner_loader must be callable"),
        "raises": (PolicyCheckpointLoadError, "checkpoint_owner_load_failed"),
        "wrong_protocol": (PolicyCheckpointLoadError, "checkpoint_owner_model_protocol_invalid"),
    }[case]
    with pytest.raises(error[0], match=error[1]) as caught:
        PolicyRuntimeBinding.from_checkpoint_resource(
            policy, admission, resource, expected_descriptor_pin=pin, expected_binding=binding,
            owner_loader=loader, bounds=((0, 1),), timing="window",
        )
    assert events == ([] if case == "noncallable" else [OPAQUE])
    if case == "raises":
        assert caught.value.__cause__ is original


def test_owner_close_enters_terminal_state_before_synchronous_callback():
    policy, admission, binding, pin, resource = _runtime_inputs()
    events = []

    class ReentrantCloseOwner(_InertRecordOwner):
        def close(self):
            self.events.append("close")
            assert runtime.closed
            runtime.close()  # No recursive disposal.
            with pytest.raises(RuntimeError, match="runtime_binding_closed"):
                runtime.reset(context={})
            with pytest.raises(RuntimeError, match="runtime_binding_closed"):
                runtime.validate_agent_binding(
                    role_id="record-reader", authority_scope="record-read"
                )

    runtime = PolicyRuntimeBinding.from_checkpoint_resource(
        policy, admission, resource, expected_descriptor_pin=pin, expected_binding=binding,
        owner_loader=lambda _: ReentrantCloseOwner(events), bounds=((0, 1),), timing="window",
    )
    runtime.close()
    assert runtime.closed and events == ["close"]

def _record_roster(entry="resource"):
    policy, admission, binding, pin, resource = _runtime_inputs()
    events = []

    def load(value):
        assert value == OPAQUE
        events.append("load")
        return _InertRecordOwner(events)

    kwargs = {"bounds": ((0, 1),), "timing": "window"}
    if entry == "resource":
        runtime = PolicyRuntimeBinding.from_checkpoint_resource(
            policy, admission, resource, expected_descriptor_pin=pin, expected_binding=binding,
            owner_loader=load, **kwargs,
        )
    elif entry == "artifact":
        runtime = PolicyRuntimeBinding.from_checkpoint_artifact(
            policy, admission, OPAQUE, owner_loader=load, **kwargs,
        )
    else:
        runtime = PolicyRuntimeBinding(policy, admission, _InertRecordOwner(events), **kwargs)
    agent = DecisionRuntimeAgent(
        DecisionRuntimeAgentSpec(
            agent_id="record", policy_id=policy.policy_id,
            domain="neutral", role_id=binding.role_id,
            authority_scope="record-read",
        ),
        runtime,
    )
    roster = DecisionRuntimeRoster([agent])
    roster.reset(episode_seed=1)
    return roster, agent, events, {
        "expected_checkpoint_descriptor_pin": pin,
        "expected_checkpoint_artifact_pin": _pin(OPAQUE),
    }


def test_live_record_member_lookup_consumes_both_independent_resource_pins(monkeypatch):
    roster, agent, events, expected = _record_roster()
    member = roster.capture_member(agent.spec.agent_id)

    def no_reverification(*args, **kwargs):
        pytest.fail("live lookup must not reopen or reload the verified resource")

    monkeypatch.setattr(resources, "verify_checkpoint_resource", no_reverification)
    monkeypatch.setattr(owner, "load_policy_checkpoint", no_reverification)
    before = events[:]
    assert roster.agent(member, **expected) is agent
    assert roster.independent_member(member, **expected) is agent
    assert roster.agent(agent.spec.agent_id) is agent
    assert roster.agent(member) is agent
    assert events == before

    # Identical metadata/bytes in a separately admitted owner cannot stand in
    # for the live member of this roster.
    alias = DecisionRuntimeRoster([agent])
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_owner_mismatch"):
        alias.agent(member, **expected)
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_transition_shared_owner"):
        roster.independent_member(member, **expected)
    assert roster.agent(member, **expected) is agent
    roster.reset(episode_seed=1)
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_stale"):
        roster.agent(member, **expected)
    fresh = roster.capture_member(agent.spec.agent_id)
    assert roster.agent(fresh, **expected) is agent
    agent.model.close()
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_not_live"):
        roster.agent(fresh, **expected)


@pytest.mark.parametrize(
    ("field", "mismatch", "code"),
    [
        ("expected_checkpoint_descriptor_pin",
         _pin(json.dumps(_metadata().as_dict(), indent=2).encode("utf-8")),
         "member_resource_descriptor_pin_mismatch"),
        ("expected_checkpoint_artifact_pin", _pin(b"different ordinary bytes"),
         "member_resource_artifact_pin_mismatch"),
        ("expected_checkpoint_descriptor_pin",
         ContentPin("other.v1", _pin(_encode(_metadata().as_dict())).digest),
         "member_resource_descriptor_pin_mismatch"),
        ("expected_checkpoint_artifact_pin", ContentPin("other.v1", _pin(OPAQUE).digest),
         "member_resource_artifact_pin_mismatch"),
        ("expected_checkpoint_descriptor_pin", None, "member_resource_expectation_invalid"),
        ("expected_checkpoint_artifact_pin", None, "member_resource_expectation_invalid"),
        ("expected_checkpoint_artifact_pin", _sha(OPAQUE), "member_resource_expectation_invalid"),
    ],
)
def test_live_record_lookup_refuses_mismatched_or_incomplete_resource_selection(field, mismatch, code):
    roster, agent, events, expected = _record_roster()
    member = roster.capture_member(agent.spec.agent_id)
    before = events[:]
    wrong = dict(expected, **{field: mismatch})
    with pytest.raises(DecisionRuntimeMemberReferenceError, match=code):
        roster.agent(member, **wrong)
    with pytest.raises(DecisionRuntimeMemberReferenceError, match=code):
        roster.independent_member(member, **wrong)
    assert events == before
    assert roster.agent(member, **expected) is agent


@pytest.mark.parametrize("entry", ["artifact", "direct"])
def test_live_record_lookup_refuses_unproved_resource_selection(entry):
    roster, agent, events, expected = _record_roster(entry)
    member = roster.capture_member(agent.spec.agent_id)
    before = events[:]
    assert roster.agent(member) is agent
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_resource_unsupported"):
        roster.agent(member, **expected)
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_resource_unsupported"):
        roster.independent_member(member, **expected)
    assert events == before


def test_live_record_pin_selection_cannot_use_unchecked_string_lookup():
    roster, agent, events, expected = _record_roster()
    before = events[:]
    with pytest.raises(DecisionRuntimeMemberReferenceError, match="member_resource_reference_required"):
        roster.agent(agent.spec.agent_id, **expected)
    assert roster.agent(agent.spec.agent_id) is agent
    assert events == before
