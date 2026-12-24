"""Exact bytes and retained checksum-owner diagnostics, without retired readers."""

import hashlib
from pathlib import Path

import pytest

from echelon_forge_sdk.composition.byte_facts import matches_raw_bytes, raw_file_facts, read_raw_file_snapshot
from tests.scenario.frozen_arnis_fixture_evidence import (
    FrozenFixtureVerificationError,
    verify_checksum_manifest,
    verify_pinned_file,
)


@pytest.fixture
def byte_fixture(tmp_path: Path):
    # Cross the streaming chunk boundary and retain exact CRLF/NUL.
    data = (b"sample\r\n\x00" * 120000) + b"end"
    path = tmp_path / "sample.bin"
    path.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    (tmp_path / "checksums.sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    return path, data, digest


def test_common_and_checksum_owner_observe_same_exact_bytes(byte_fixture):
    path, data, digest = byte_fixture
    snapshot = read_raw_file_snapshot(path)
    assert snapshot.path == path
    assert snapshot.data == data
    assert snapshot.sha256 == digest
    assert snapshot.size == len(data)
    assert raw_file_facts(path) == (digest, len(data))
    assert matches_raw_bytes(snapshot.data, sha256=digest, size=len(data))
    assert verify_checksum_manifest(path.parent) == {path.name: digest}
    verify_pinned_file(path.parent, path.name, digest, len(data))


def test_maintained_checksum_owner_keeps_digest_diagnostic(byte_fixture):
    path, data, digest = byte_fixture
    path.write_bytes(data[:-1] + b"x")
    assert not matches_raw_bytes(path.read_bytes(), sha256=digest)
    with pytest.raises(FrozenFixtureVerificationError, match="checksum mismatch"):
        verify_checksum_manifest(path.parent)
    with pytest.raises(FrozenFixtureVerificationError, match="checksum or byte length mismatch"):
        verify_pinned_file(path.parent, path.name, digest, len(data))


def test_pinned_source_checks_byte_length_without_legacy_string_coercion(byte_fixture):
    path, data, digest = byte_fixture
    with pytest.raises(FrozenFixtureVerificationError, match="checksum or byte length mismatch"):
        verify_pinned_file(path.parent, path.name, digest, len(data) + 1)
    assert not matches_raw_bytes(data, sha256=digest, size=len(data) + 1)


@pytest.mark.parametrize("data", [b"", b"a\n", b"a\r\n"])
def test_common_and_checksum_owner_see_zero_and_line_endings(tmp_path, data):
    path = tmp_path / "document.bin"
    path.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    (tmp_path / "checksums.sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    snapshot = read_raw_file_snapshot(path)
    assert snapshot.data == data
    assert raw_file_facts(path) == (snapshot.sha256, snapshot.size) == (digest, len(data))
    assert verify_checksum_manifest(tmp_path)[path.name] == digest


@pytest.mark.parametrize("name", ["sample\\name.bin", "../sample.bin"])
def test_lexical_path_diagnostics_remain_at_checksum_owner(tmp_path, name):
    (tmp_path / "checksums.sha256").write_text(f"{'0' * 64}  {name}\n", encoding="utf-8")
    with pytest.raises(FrozenFixtureVerificationError, match="unsafe checksum path"):
        verify_checksum_manifest(tmp_path)


def test_directory_is_not_a_readable_byte_resource(tmp_path):
    directory = tmp_path / "folder"
    directory.mkdir()
    (tmp_path / "checksums.sha256").write_text(f"{'0' * 64}  folder\n", encoding="utf-8")
    for reader in (read_raw_file_snapshot, raw_file_facts):
        with pytest.raises(OSError):
            reader(directory)
    with pytest.raises(OSError):
        verify_checksum_manifest(tmp_path)
