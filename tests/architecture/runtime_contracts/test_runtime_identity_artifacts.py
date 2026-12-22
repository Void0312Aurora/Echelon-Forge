"""File producer/reader qualification of the proposed passive identity profile."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from python.runtime_contracts.runtime_identity_projection import RuntimeIdentityProjectionError
from tests.support.standalone_cpp_fixture import run_standalone_cpp_fixture
from tools.maintenance.runtime_identity_artifacts import (
    DIGEST_NAME,
    PAYLOAD_NAME,
    check_identity_artifacts,
    produce_identity_artifacts,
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
