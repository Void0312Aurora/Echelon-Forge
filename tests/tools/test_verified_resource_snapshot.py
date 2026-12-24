"""Neutral snapshot ownership and checksum duplicate boundaries."""

from __future__ import annotations

import hashlib
import json
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from echelon_forge_sdk.composition.byte_facts import RawFileSnapshot, raw_file_facts, read_raw_file_snapshot
from tests.scenario import frozen_arnis_fixture_evidence as owner
from tests.scenario.frozen_arnis_fixture_evidence import FrozenFixtureVerificationError, verify_checksum_manifest


def test_snapshot_consumes_same_bytes_after_path_replacement(tmp_path):
    path = tmp_path / "sample.json"
    path.write_bytes(b'{\r\n  "value":"old"\r\n}\r\n')
    snapshot = read_raw_file_snapshot(path)
    replacement = tmp_path / "replacement.json"
    replacement.write_bytes(b'{\r\n  "value":"new"\r\n}\r\n')
    replacement.replace(path)
    assert json.loads(snapshot.data) == {"value": "old"}
    assert json.loads(path.read_bytes()) == {"value": "new"}


@pytest.mark.parametrize("alias_kind", ["lexical", "symlink"])
def test_checksum_inventory_rejects_duplicate_resolved_resource_before_second_read(tmp_path, alias_kind, monkeypatch):
    path = tmp_path / "sample.bin"
    path.write_bytes(b"neutral")
    digest, _ = raw_file_facts(path)
    if alias_kind == "lexical":
        alias = "./sample.bin"
    else:
        link = tmp_path / "alias.bin"
        try:
            link.symlink_to(path.name)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f"file symlinks unavailable: {exc}")
        alias = link.name
    (tmp_path / "checksums.sha256").write_text(f"{digest}  sample.bin\n{digest}  {alias}\n", encoding="utf-8")
    reads = []
    facts = owner.raw_file_facts
    def count_read(target):
        reads.append(target)
        return facts(target)
    monkeypatch.setattr(owner, "raw_file_facts", count_read)
    with pytest.raises(FrozenFixtureVerificationError, match="duplicate checksum path"):
        verify_checksum_manifest(tmp_path)
    assert reads == [path.resolve()]


def test_checksum_inventory_keeps_separate_paths_with_equal_content(tmp_path):
    data = b"neutral\r\n\x00"
    first, second = tmp_path / "first.bin", tmp_path / "second.bin"
    first.write_bytes(data)
    second.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    (tmp_path / "checksums.sha256").write_text(f"{digest}  first.bin\n{digest}  second.bin\n", encoding="utf-8")
    assert verify_checksum_manifest(tmp_path) == {"first.bin": digest, "second.bin": digest}
    assert read_raw_file_snapshot(first) != read_raw_file_snapshot(second)
    assert read_raw_file_snapshot(first).data == read_raw_file_snapshot(second).data == data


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
