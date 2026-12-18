"""Neutral byte ownership checks for retained source evidence readers."""

from __future__ import annotations

import hashlib
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from python.composition.byte_facts import RawFileSnapshot, read_raw_file_snapshot
from tests.scenario.frozen_arnis_import_evidence import (
    _ImportFailure,
    _artifact_inventory,
    _load_json as load_import_evidence_json,
)
from tests.tools.frozen_arnis_reader_evidence import (
    ContinuousBundleVisualizationError,
    _load_json as load_preview_evidence_json,
    _verify_artifact,
)


def _record(path: Path, data: bytes) -> dict:
    path.write_bytes(data)
    return {
        "artifact_id": "sample",
        "path": path.name,
        "sha256": hashlib.sha256(data).hexdigest(),
        "byte_length": len(data),
    }


@pytest.mark.parametrize("owner", ["import", "preview"])
def test_verified_resource_consumes_same_bytes_after_path_replacement(tmp_path, owner):
    path = tmp_path / "sample.json"
    record = _record(path, b'{\r\n  "value":"old"\r\n}\r\n')

    if owner == "import":
        _, resources = _artifact_inventory(tmp_path, {"artifacts": [record]})
        verified = resources["sample"]
    else:
        verified = _verify_artifact(tmp_path, record)

    replacement = tmp_path / "replacement.json"
    replacement.write_bytes(b'{\r\n  "value":"new"\r\n}\r\n')
    replacement.replace(path)

    if owner == "import":
        assert load_import_evidence_json(verified, code="sample_invalid") == {"value": "old"}
    else:
        assert load_preview_evidence_json(verified) == {"value": "old"}


@pytest.mark.parametrize("owner", ["import", "preview"])
def test_verified_resource_checks_digest_before_size_admission(tmp_path, owner):
    record = _record(tmp_path / "sample.bin", b"original\r\n\x00")
    record["sha256"] = "0" * 64
    record["byte_length"] = "not a size"

    if owner == "import":
        with pytest.raises(_ImportFailure, match="artifact checksum mismatch") as info:
            _artifact_inventory(tmp_path, {"artifacts": [record]})
        assert info.value.code == "environment_substrate_arnis_checksum_mismatch"
    else:
        with pytest.raises(ContinuousBundleVisualizationError, match="artifact SHA-256 mismatch"):
            _verify_artifact(tmp_path, record)


@pytest.mark.parametrize("alias_kind", ["lexical", "symlink"])
def test_verified_inventory_rejects_duplicate_resolved_resource(
    tmp_path, alias_kind, monkeypatch,
):
    path = tmp_path / "sample.bin"
    original = _record(path, b"neutral")
    if alias_kind == "lexical":
        alias = "./sample.bin"
    else:
        link = tmp_path / "alias.bin"
        try:
            link.symlink_to(path.name)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f"file symlinks unavailable: {exc}")
        alias = link.name
    duplicate = dict(original, artifact_id="other", path=alias)
    reads = []
    original_read = Path.read_bytes

    def count_read(target):
        reads.append(target)
        return original_read(target)

    monkeypatch.setattr(Path, "read_bytes", count_read)

    with pytest.raises(_ImportFailure, match="artifact path is duplicated") as info:
        _artifact_inventory(tmp_path, {"artifacts": [original, duplicate]})
    assert info.value.code == "environment_substrate_arnis_bundle_invalid"
    assert reads == [path.resolve()]


def test_verified_inventory_keeps_separate_paths_with_equal_content(tmp_path):
    data = b"neutral\r\n\x00"
    first = _record(tmp_path / "first.bin", data)
    second = dict(_record(tmp_path / "second.bin", data), artifact_id="other")
    by_id, resources = _artifact_inventory(tmp_path, {"artifacts": [first, second]})
    assert list(by_id) == ["sample", "other"]
    assert resources["sample"] != resources["other"]
    assert resources["sample"].data == resources["other"].data == data


def test_raw_snapshot_owns_one_read_and_immutable_facts(tmp_path, monkeypatch):
    data = b"neutral\r\n\x00"
    path = tmp_path / "sample.bin"
    path.write_bytes(data)
    reads = []
    original_read = Path.read_bytes

    def count_read(target):
        reads.append(target)
        return original_read(target)

    monkeypatch.setattr(Path, "read_bytes", count_read)
    snapshot = read_raw_file_snapshot(path)
    path.write_bytes(b"changed")
    assert reads == [path]
    assert snapshot.path == path
    assert snapshot.data == data
    assert snapshot.size == len(data)
    assert snapshot.sha256 == hashlib.sha256(data).hexdigest()
    with pytest.raises(FrozenInstanceError):
        snapshot.data = b"changed"
    with pytest.raises(TypeError, match="immutable bytes"):
        RawFileSnapshot(path, bytearray(data))
