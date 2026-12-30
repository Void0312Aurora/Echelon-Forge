"""File producer/reader qualification of the proposed passive identity profile."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from python.composition.declarations import ContentPin
from python.runtime_contracts.runtime_identity_projection import (
    DIGEST_PROFILE,
    MAX_ARTIFACT_BYTES,
    SCHEMA_VERSION,
    RuntimeIdentityArtifactSelection,
    RuntimeIdentityProjectionError,
    read_verified_runtime_identity,
)
from tests.support.standalone_cpp_fixture import run_standalone_cpp_fixture
from tools.maintenance.runtime_identity_artifacts import (
    DIGEST_NAME,
    PAYLOAD_NAME,
    check_identity_artifacts,
    produce_identity_artifacts,
    publish_identity_artifact_bytes,
    read_identity_artifact_files,
    republish_identity_artifacts,
)

_ROOT = Path(__file__).resolve().parents[3]
_KIND = "runtime_identity_128"
_VALUE = {"high": 2**64 - 1, "low": 2**53 + 1}


def _source(path: Path, value: dict) -> str:
    raw = json.dumps(value).encode("utf-8")
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def _produce(tmp_path: Path) -> tuple[Path, Path, str]:
    source = tmp_path / "source.json"
    artifacts = tmp_path / "products"
    digest = produce_identity_artifacts(
        source, artifacts, kind=_KIND, expected_source_sha256=_source(source, _VALUE)
    )
    return source, artifacts, digest


def test_real_artifact_pair_and_repeatable_publication(tmp_path):
    source, artifacts, digest = _produce(tmp_path)
    before = (artifacts / PAYLOAD_NAME).read_bytes()
    assert digest == hashlib.sha256(before).hexdigest()
    assert digest != hashlib.sha256(source.read_bytes()).hexdigest()
    assert (artifacts / DIGEST_NAME).read_bytes() == (digest + "\n").encode("ascii")
    assert check_identity_artifacts(artifacts, expected_kind=_KIND, expected_sha256=digest) == _VALUE
    unrelated = artifacts / "unrelated.txt"
    unrelated.write_text("keep")
    new_digest = produce_identity_artifacts(
        source, artifacts, kind=_KIND, expected_source_sha256=hashlib.sha256(source.read_bytes()).hexdigest()
    )
    assert new_digest == digest
    assert (artifacts / PAYLOAD_NAME).read_bytes() == before
    assert unrelated.read_text() == "keep"


@pytest.mark.parametrize("changed", ["digest", "payload", "missing-digest", "missing-payload", "kind"])
def test_separate_reader_rejects_invalid_artifact_selection(tmp_path, changed):
    _, artifacts, digest = _produce(tmp_path)
    kind = _KIND
    if changed == "digest":
        (artifacts / DIGEST_NAME).write_bytes(digest.encode("ascii") + b"\r\n")
    elif changed == "payload":
        (artifacts / PAYLOAD_NAME).write_bytes((artifacts / PAYLOAD_NAME).read_bytes() + b"\n")
    elif changed == "missing-digest":
        (artifacts / DIGEST_NAME).unlink()
    elif changed == "missing-payload":
        (artifacts / PAYLOAD_NAME).unlink()
    else:
        kind = "runtime_host_identity"
    with pytest.raises((RuntimeIdentityProjectionError, FileNotFoundError)):
        check_identity_artifacts(artifacts, expected_kind=kind, expected_sha256=digest)


def test_changed_source_or_wrong_pin_does_not_replace_existing_pair(tmp_path):
    source, artifacts, digest = _produce(tmp_path)
    source_pin = hashlib.sha256(source.read_bytes()).hexdigest()
    _source(source, {"high": 3, "low": 4})
    with pytest.raises(RuntimeIdentityProjectionError, match="source does not match"):
        produce_identity_artifacts(
            source, artifacts, kind=_KIND, expected_source_sha256=source_pin
        )
    assert check_identity_artifacts(artifacts, expected_kind=_KIND, expected_sha256=digest) == _VALUE


@pytest.mark.parametrize("document", [
    b'{"high":1,"high":2,"low":3}',
    b'{"high":1.0,"low":3}',
    b'{"high":"1","low":3}',
    b'{"high":true,"low":3}',
    b'{"high":1,"low":3,"extra":4}',
    b'{"high":18446744073709551616,"low":3}',
    b'\xff',
])
def test_invalid_source_refuses_publication(tmp_path, document):
    source = tmp_path / "source.json"
    source.write_bytes(document)
    artifacts = tmp_path / "products"
    with pytest.raises(RuntimeIdentityProjectionError):
        produce_identity_artifacts(
            source, artifacts, kind=_KIND, expected_source_sha256=hashlib.sha256(document).hexdigest()
        )
    assert not artifacts.exists()


def test_staging_failure_preserves_reader_and_previous_pair_then_allows_retry(tmp_path, monkeypatch):
    source, out, digest = _produce(tmp_path)
    selected = RuntimeIdentityArtifactSelection(_KIND, SCHEMA_VERSION, ContentPin(DIGEST_PROFILE, digest))
    retained = read_identity_artifact_files(out, selection=selected)
    new_value = {"high": 4, "low": 7}
    pin = _source(source, new_value)
    write = Path.write_bytes

    def truncate_digest(path, raw):
        return write(path, raw[:-1] if path.name == DIGEST_NAME else raw)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "write_bytes", truncate_digest)
        with pytest.raises(OSError, match="staged artifact"):
            produce_identity_artifacts(source, out, kind=_KIND, expected_source_sha256=pin)
    assert read_identity_artifact_files(out, selection=selected).data == retained.data
    assert {p.name for p in out.iterdir()} == {PAYLOAD_NAME, DIGEST_NAME}
    current = produce_identity_artifacts(source, out, kind=_KIND, expected_source_sha256=pin)
    assert current != digest and check_identity_artifacts(out, expected_kind=_KIND, expected_sha256=current) == new_value
    with pytest.raises(RuntimeIdentityProjectionError, match="detached digest"):
        read_identity_artifact_files(out, selection=selected)
    assert retained.value_copy() == _VALUE


def test_producer_refuses_source_destination_alias(tmp_path):
    source = tmp_path / PAYLOAD_NAME
    pin = _source(source, _VALUE)
    with pytest.raises(ValueError, match="alias"):
        produce_identity_artifacts(source, tmp_path, kind=_KIND, expected_source_sha256=pin)
    assert hashlib.sha256(source.read_bytes()).hexdigest() == pin
    assert not (tmp_path / DIGEST_NAME).exists()


def _command(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-B", "-m", "tools.maintenance.runtime_identity_artifacts", *args],
        cwd=_ROOT, capture_output=True, timeout=30, check=False,
    )


def test_actual_cli_handoff_requires_independently_selected_digest(tmp_path):
    source = tmp_path / "source.json"
    out = tmp_path / "artifact"
    source_sha256 = _source(source, _VALUE)
    produced = _command("produce", "--source", str(source), "--source-sha256", source_sha256,
                        "--out", str(out), "--kind", _KIND)
    assert produced.returncode == 0, produced.stderr
    receipt = json.loads(produced.stdout)
    assert receipt["source_sha256"] == source_sha256
    expected = hashlib.sha256((out / PAYLOAD_NAME).read_bytes()).hexdigest()
    assert receipt["sha256"] == expected
    check_args = ["check", "--artifact-dir", str(out), "--kind", _KIND]
    result = _command(*check_args, "--sha256", expected)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] == "verified"
    for options in (("--schema-version", "other-version"), ("--digest-profile", "other-profile")):
        invalid_profile = _command(*check_args, "--sha256", expected, *options)
        assert invalid_profile.returncode != 0 and not invalid_profile.stdout
    invalid = _command(*check_args, "--sha256", "0" * 64)
    assert invalid.returncode != 0
    assert not invalid.stdout
    # Changing both stored files to a new valid pair cannot override the old
    # independently selected expected digest.
    replacement_pin = _source(source, {"high": 3, "low": 4})
    produce_identity_artifacts(source, out, kind=_KIND, expected_source_sha256=replacement_pin)
    assert _command(*check_args, "--sha256", expected).returncode != 0


def test_producer_accepts_independently_projected_payload_and_cli(tmp_path):
    source, artifacts, digest = _produce(tmp_path)
    projection = tmp_path / "projected.json"
    projection.write_bytes((artifacts / PAYLOAD_NAME).read_bytes())
    new_out = tmp_path / "external"
    source_pin = hashlib.sha256(source.read_bytes()).hexdigest()
    result = _command(
        "produce", "--source", str(source), "--source-sha256", source_pin,
        "--out", str(new_out), "--kind", _KIND, "--projected-payload", str(projection),
    )
    assert result.returncode == 0, result.stderr
    assert (new_out / PAYLOAD_NAME).read_bytes() == projection.read_bytes()
    assert check_identity_artifacts(new_out, expected_kind=_KIND, expected_sha256=digest) == _VALUE
    for options in (("--schema-version", "other-version"), ("--digest-profile", "other-profile")):
        invalid = _command(
            "produce", "--source", str(source), "--source-sha256", source_pin,
            "--out", str(new_out), "--kind", _KIND, "--projected-payload", str(projection), *options,
        )
        assert invalid.returncode != 0 and not invalid.stdout
        assert check_identity_artifacts(new_out, expected_kind=_KIND, expected_sha256=digest) == _VALUE


@pytest.mark.parametrize("alternate", [
    b"", b"{}", b'{"kind":"runtime_identity_128","schema_version":"wrong","value":{"high":"1","low":"2"}}',
])
def test_projected_payload_mismatch_never_replaces_pair(tmp_path, alternate):
    source, artifacts, digest = _produce(tmp_path)
    projection = tmp_path / "projected.json"
    projection.write_bytes(alternate)
    with pytest.raises(RuntimeIdentityProjectionError, match="does not match pinned source"):
        produce_identity_artifacts(
            source, artifacts, kind=_KIND, expected_source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            projected_payload_path=projection,
        )
    assert check_identity_artifacts(artifacts, expected_kind=_KIND, expected_sha256=digest) == _VALUE


def test_projected_payload_cannot_alias_destination(tmp_path):
    source, artifacts, digest = _produce(tmp_path)
    with pytest.raises(ValueError, match="alias"):
        produce_identity_artifacts(
            source, artifacts, kind=_KIND, expected_source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            projected_payload_path=artifacts / PAYLOAD_NAME,
        )
    assert check_identity_artifacts(artifacts, expected_kind=_KIND, expected_sha256=digest) == _VALUE


def _native_named_values(output: str) -> dict:
    source = {}
    for line in output.splitlines():
        path, value = line.split("\t")
        *parents, key = path.split(".")
        target = source
        for parent in parents:
            target = target.setdefault(parent, {})
        assert key not in target
        target[key] = int(value)
    return source


def test_native_named_value_fixture_through_real_artifact_files(tmp_path):
    source = _ROOT / "tests/fixtures/runtime_contracts/runtime_identity_named_values.cpp"
    output = run_standalone_cpp_fixture(
        source, tmp_path, standard=20, includes=(_ROOT / "include",)
    )
    values = _native_named_values(output)
    assert set(values) == {
        "runtime_identity_128", "runtime_host_identity", "runtime_incarnation_ref",
        "runtime_world_ref", "runtime_entity_ref", "runtime_episode_ref",
        "runtime_request_ref", "runtime_result_ref",
    }
    assert values[_KIND] == _VALUE
    for kind, value in values.items():
        source_path = tmp_path / f"{kind}.json"
        out = tmp_path / kind
        source_digest = _source(source_path, value)
        digest = produce_identity_artifacts(
            source_path, out, kind=kind, expected_source_sha256=source_digest
        )
        assert check_identity_artifacts(out, expected_kind=kind, expected_sha256=digest) == value


def _selected(digest: str, *, kind=_KIND, version=SCHEMA_VERSION, profile=DIGEST_PROFILE):
    return RuntimeIdentityArtifactSelection(kind, version, ContentPin(profile, digest))


def test_actual_owner_consumes_immutable_snapshot_without_reopening_source(tmp_path):
    _, artifacts, digest = _produce(tmp_path)
    selected = _selected(digest)
    snapshot = read_identity_artifact_files(artifacts, selection=selected)
    exact = snapshot.data
    assert snapshot.value == _VALUE
    copy = snapshot.value_copy()
    copy["low"] = 0
    assert snapshot.value["low"] == _VALUE["low"]
    with pytest.raises(TypeError):
        snapshot.value["low"] = 0
    # Explicitly demonstrate that the consuming publication path takes the
    # already checked immutable bytes, not the producer's mutable path.
    (artifacts / PAYLOAD_NAME).write_bytes(b"changed source")
    (artifacts / DIGEST_NAME).unlink()
    out = tmp_path / "copied"
    published = publish_identity_artifact_bytes(out, snapshot.data, selection=selected)
    assert published.data == exact
    assert published.selection == selected
    assert (out / PAYLOAD_NAME).read_bytes() == exact
    assert (out / DIGEST_NAME).read_bytes() == (digest + "\n").encode("ascii")
    assert read_identity_artifact_files(out, selection=selected).value == _VALUE


@pytest.mark.parametrize("dimension", ["version", "profile", "kind", "pin", "body-type", "oversize"])
def test_actual_byte_publication_rejects_bad_selection_before_touching_pair(tmp_path, dimension):
    _, artifacts, digest = _produce(tmp_path)
    exact = (artifacts / PAYLOAD_NAME).read_bytes()
    selected = _selected(digest)
    payload = exact
    if dimension == "version":
        selected = _selected(digest, version="ef.runtime-identity-projection.v2")
    elif dimension == "profile":
        selected = _selected(digest, profile="other-profile")
    elif dimension == "kind":
        selected = _selected(digest, kind="runtime_world_ref")
    elif dimension == "pin":
        selected = _selected("0" * 64)
    elif dimension == "body-type":
        payload = bytearray(exact)
    else:
        payload = b" " * (MAX_ARTIFACT_BYTES + 1)
        selected = _selected(hashlib.sha256(payload).hexdigest())
    with pytest.raises(RuntimeIdentityProjectionError):
        publish_identity_artifact_bytes(artifacts, payload, selection=selected)
    assert (artifacts / PAYLOAD_NAME).read_bytes() == exact
    assert (artifacts / DIGEST_NAME).read_bytes() == (digest + "\n").encode("ascii")


def test_actual_republish_cli_and_reader_exactness(tmp_path):
    _, artifacts, digest = _produce(tmp_path)
    expected = (artifacts / PAYLOAD_NAME).read_bytes()
    candidate = tmp_path / "independent.json"
    candidate.write_bytes(expected)
    out = tmp_path / "copy"
    arguments = ("republish", "--artifact-dir", str(artifacts), "--out", str(out),
                 "--kind", _KIND, "--sha256", digest, "--verified-payload", str(candidate))
    completed = _command(*arguments, "--schema-version", SCHEMA_VERSION, "--digest-profile", DIGEST_PROFILE)
    assert completed.returncode == 0, completed.stderr
    receipt = json.loads(completed.stdout)
    assert receipt == {"status": "republished", "kind": _KIND, "schema_version": SCHEMA_VERSION,
                       "digest_profile": DIGEST_PROFILE, "sha256": digest}
    assert (out / PAYLOAD_NAME).read_bytes() == expected
    assert check_identity_artifacts(out, expected_kind=_KIND, expected_sha256=digest) == _VALUE
    # Canonical equality cannot be replaced with a semantic-equivalent encoding.
    candidate.write_bytes(expected + b"\n")
    failed = _command(*arguments)
    assert failed.returncode != 0
    assert not failed.stdout
    assert (out / PAYLOAD_NAME).read_bytes() == expected
    # Version/profile unsupported even when every byte and pin match.
    candidate.write_bytes(expected)
    for selection_args in (("--schema-version", "ef.runtime-identity-projection.v2"),
                           ("--digest-profile", "other-profile")):
        failed = _command(*arguments, *selection_args)
        assert failed.returncode != 0 and not failed.stdout
    assert (out / PAYLOAD_NAME).read_bytes() == expected


def test_republication_refuses_alias_and_disagreed_stored_pair(tmp_path):
    _, artifacts, digest = _produce(tmp_path)
    selected = _selected(digest)
    exact = (artifacts / PAYLOAD_NAME).read_bytes()
    with pytest.raises(ValueError, match="alias"):
        republish_identity_artifacts(artifacts, artifacts, selection=selected)
    out = tmp_path / "copy"
    (artifacts / DIGEST_NAME).write_bytes((digest + "\r\n").encode("ascii"))
    with pytest.raises(RuntimeIdentityProjectionError):
        republish_identity_artifacts(artifacts, out, selection=selected)
    assert not out.exists()
    assert (artifacts / PAYLOAD_NAME).read_bytes() == exact


def test_direct_verified_reader_freezes_nested_values():
    payload = b'{"kind":"runtime_host_identity","schema_version":"ef.runtime-identity-projection.v1","value":{"boot_id":{"high":"1","low":"2"},"host_id":{"high":"3","low":"4"}}}'
    # This direct owner API also proves that expected bytes, not a path or
    # mutable source mapping, drive handoff.
    verified = read_verified_runtime_identity(
        payload, selection=_selected(hashlib.sha256(payload).hexdigest(), kind="runtime_host_identity"),
    )
    assert verified.data is payload
    assert verified.value == {"boot_id": {"high": 1, "low": 2}, "host_id": {"high": 3, "low": 4}}
    with pytest.raises(TypeError):
        verified.value["host_id"]["high"] = 0
    ordinary = verified.value_copy()
    ordinary["host_id"]["high"] = 0
    assert verified.value["host_id"]["high"] == 3
