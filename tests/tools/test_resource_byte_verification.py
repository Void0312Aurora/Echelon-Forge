"""Independent byte fixtures for maintained resource verification consumers."""

import hashlib
from pathlib import Path

import pytest

from tests.scenario.frozen_arnis_import_evidence import (
    _ImportFailure,
    _artifact_inventory,
)
from tests.scenario.frozen_arnis_fixture_evidence import (
    FrozenFixtureVerificationError,
    verify_checksum_manifest,
)
from tests.tools.frozen_arnis_reader_evidence import (
    ContinuousBundleVisualizationError,
    _verify_artifact,
)


@pytest.fixture
def byte_fixture(tmp_path: Path):
    # Cross the historical streaming chunk boundary and retain exact CRLF/NUL.
    data = (b"sample\r\n\x00" * 120000) + b"end"
    target = tmp_path / "sample.bin"
    target.write_bytes(data)
    record = {
        "artifact_id": "sample",
        "path": target.name,
        "sha256": hashlib.sha256(data).hexdigest(),
        "byte_length": len(data),
    }
    (tmp_path / "checksums.sha256").write_text(
        f"{record['sha256']}  {target.name}\n", encoding="utf-8",
    )
    return target, record


def test_verifiers_observe_same_exact_bytes(byte_fixture):
    path, record = byte_fixture
    by_id, snapshots = _artifact_inventory(path.parent, {"artifacts": [record]})
    assert by_id == {"sample": record}
    assert list(snapshots) == ["sample"]
    snapshot = snapshots["sample"]
    assert snapshot.path == path.resolve()
    assert snapshot.data == path.read_bytes()
    assert snapshot.sha256 == record["sha256"]
    assert snapshot.size == record["byte_length"]
    assert _verify_artifact(path.parent, record) == snapshot
    assert verify_checksum_manifest(path.parent) == {path.name: record["sha256"]}


def test_verifiers_keep_owner_error_vocabulary(byte_fixture):
    path, record = byte_fixture
    path.write_bytes(path.read_bytes()[:-1] + b"x")
    with pytest.raises(_ImportFailure, match="artifact checksum mismatch") as info:
        _artifact_inventory(path.parent, {"artifacts": [record]})
    assert info.value.code == "environment_substrate_arnis_checksum_mismatch"
    with pytest.raises(ContinuousBundleVisualizationError, match="artifact SHA-256 mismatch"):
        _verify_artifact(path.parent, record)
    with pytest.raises(FrozenFixtureVerificationError, match="checksum mismatch"):
        verify_checksum_manifest(path.parent)


def test_verifiers_keep_distinct_owner_size_admission(byte_fixture):
    path, record = byte_fixture
    string_size = dict(record, byte_length=str(record["byte_length"]))
    assert _artifact_inventory(path.parent, {"artifacts": [string_size]})[1]["sample"].path == path.resolve()
    with pytest.raises(ContinuousBundleVisualizationError, match="artifact byte length mismatch"):
        _verify_artifact(path.parent, string_size)


@pytest.mark.parametrize("data", [b"", b"a\n", b"a\r\n"])
def test_verifiers_see_zero_and_line_endings(tmp_path, data):
    p = tmp_path / "document.bin"
    p.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    record = {"artifact_id": "doc", "path": p.name, "sha256": digest, "byte_length": len(data)}
    (tmp_path / "checksums.sha256").write_text(f"{digest}  {p.name}\n", encoding="utf-8")
    snapshot = _artifact_inventory(tmp_path, {"artifacts": [record]})[1]["doc"]
    assert snapshot.path == p.resolve()
    assert snapshot.data == data
    assert _verify_artifact(tmp_path, record) == snapshot
    assert verify_checksum_manifest(tmp_path)[p.name] == digest


@pytest.mark.parametrize(
    ("name", "import_message"),
    [("sample\\name.bin", "is not portable"), ("../sample.bin", "escapes the bundle")],
)
def test_lexical_path_diagnostics_remain_owner_specific(tmp_path, name, import_message):
    record = {"artifact_id": "doc", "path": name, "sha256": "0" * 64, "byte_length": 0}
    (tmp_path / "checksums.sha256").write_text(f"{record['sha256']}  {name}\n", encoding="utf-8")
    with pytest.raises(_ImportFailure, match=import_message) as info:
        _artifact_inventory(tmp_path, {"artifacts": [record]})
    assert info.value.code == "environment_substrate_arnis_artifact_path_invalid"
    with pytest.raises(ContinuousBundleVisualizationError, match="unsafe artifact path"):
        _verify_artifact(tmp_path, record)
    with pytest.raises(FrozenFixtureVerificationError, match="unsafe checksum path"):
        verify_checksum_manifest(tmp_path)


def test_no_file_is_admitted_by_directory_confined_path(tmp_path):
    # Importer/preview require regular files before IO. The checksum reader
    # retains its original IO error rather than translating it into an artifact error.
    (tmp_path / "folder").mkdir()
    record = {"artifact_id": "doc", "path": "folder", "sha256": "0" * 64, "byte_length": 0}
    (tmp_path / "checksums.sha256").write_text(f"{record['sha256']}  folder\n", encoding="utf-8")
    with pytest.raises(_ImportFailure, match="is not a regular file"):
        _artifact_inventory(tmp_path, {"artifacts": [record]})
    with pytest.raises(ContinuousBundleVisualizationError, match="is not a file"):
        _verify_artifact(tmp_path, record)
    with pytest.raises(OSError):
        verify_checksum_manifest(tmp_path)
