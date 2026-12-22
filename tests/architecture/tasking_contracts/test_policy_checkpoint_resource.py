"""Independent static handoff of an ordinary inert resource's exact bytes."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from python.composition.declarations import ContentPin, DeclarationKey
from python.tasking_contracts.policy import PolicyCheckpoint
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
    with pytest.raises(ValueError, match=r"^policy\.checkpoint_artifact_digest_mismatch:"):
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
