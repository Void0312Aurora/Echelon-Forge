"""Preserve evidence obligations of the retired CLI for the two frozen fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from python.composition.byte_facts import raw_file_facts
from tests.scenario.frozen_arnis_import_evidence import import_arnis_environment_bundle
from tests.scenario.frozen_arnis_fixture_evidence import (
    FrozenFixtureVerificationError,
    verify_checksum_manifest,
    verify_pinned_file,
    verify_retained_bundle,
    verify_retained_request_expectations,
)


_ROOT = Path(__file__).parent / "fixtures" / "environment_substrate" / "arnis_bundle_v1"
_ENVELOPES = {
    "chicago_river_phase1": "df106db5af972ee7ede787248b3a41430132e46beb5a972dc2f1350695267643",
    "eastern_plain_infantry_phase1": "9c5291a4fa147063ef5ad9d36fb76e51f4831775680bac5383dd0820b38559d2",
}


@pytest.mark.parametrize("name", list(_ENVELOPES))
def test_frozen_checksum_envelope_and_source_pin(name: str) -> None:
    fixture = _ROOT / name
    bundle = fixture / "expected"
    assert raw_file_facts(bundle / "checksums.sha256")[0] == _ENVELOPES[name]
    assert len(verify_checksum_manifest(bundle)) == 7
    request = json.loads((fixture / "request.json").read_text(encoding="utf-8"))
    source = request["source_input"]
    verify_pinned_file(fixture / source["path"], source["sha256"], source["byte_length"])


def test_verify_bundle_reports_retained_continuous_identity() -> None:
    fixture = _ROOT / "chicago_river_phase1"
    bundle = fixture / "expected"
    result = import_arnis_environment_bundle(bundle)
    verification = verify_retained_bundle(bundle, result)
    verify_retained_request_expectations(fixture / "request.json", bundle, verification)
    assert verification["valid"] is True
    assert verification["object_count"] == 511
    assert verification["bundle_digest_sha256"] == (
        "524064a993f83bd1c25c6b5b039ba2ee5c11fd5fae3a9a3cb9a8d617a609571d"
    )


def test_pinned_file_rejects_changed_input(tmp_path: Path) -> None:
    original = tmp_path / "original.bin"
    original.write_bytes(b"original")
    pin = raw_file_facts(original)
    original.write_bytes(b"modified")
    with pytest.raises(FrozenFixtureVerificationError, match="frozen source input"):
        verify_pinned_file(original, *pin)


def test_checksum_verifier_rejects_path_escape(tmp_path: Path) -> None:
    (tmp_path / "checksums.sha256").write_text(
        f"{'0' * 64}  ../escape\n", encoding="utf-8",
    )
    with pytest.raises(FrozenFixtureVerificationError, match="unsafe checksum path"):
        verify_checksum_manifest(tmp_path)


def test_checksum_verifier_rejects_lexical_path_alias(tmp_path: Path) -> None:
    nested = tmp_path / "nested"
    nested.mkdir()
    payload = nested / "sample.bin"
    payload.write_bytes(b"sample")
    digest, _ = raw_file_facts(payload)
    (tmp_path / "checksums.sha256").write_text(
        f"{digest}  nested/sample.bin\n{digest}  nested/./sample.bin\n",
        encoding="utf-8",
    )
    with pytest.raises(FrozenFixtureVerificationError, match="duplicate checksum path"):
        verify_checksum_manifest(tmp_path)


def test_checksum_verifier_rejects_resolved_path_alias(tmp_path: Path) -> None:
    payload = tmp_path / "sample.bin"
    payload.write_bytes(b"sample")
    alias = tmp_path / "alias.bin"
    try:
        alias.symlink_to(payload.name)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"file symlinks unavailable: {exc}")
    digest, _ = raw_file_facts(payload)
    (tmp_path / "checksums.sha256").write_text(
        f"{digest}  {payload.name}\n{digest}  {alias.name}\n", encoding="utf-8",
    )
    with pytest.raises(FrozenFixtureVerificationError, match="duplicate checksum path"):
        verify_checksum_manifest(tmp_path)


def test_checksum_verifier_allows_distinct_paths_with_equal_bytes(tmp_path: Path) -> None:
    first = tmp_path / "first.bin"
    second = tmp_path / "second.bin"
    first.write_bytes(b"sample")
    second.write_bytes(first.read_bytes())
    digest, _ = raw_file_facts(first)
    (tmp_path / "checksums.sha256").write_text(
        f"{digest}  {first.name}\n{digest}  {second.name}\n", encoding="utf-8",
    )
    assert verify_checksum_manifest(tmp_path) == {first.name: digest, second.name: digest}


def test_checksum_verifier_rejects_manifest_outside_owner_root(tmp_path: Path) -> None:
    root = tmp_path / "owner"
    root.mkdir()
    payload = root / "sample.bin"
    payload.write_bytes(b"sample")
    digest, _ = raw_file_facts(payload)
    external_manifest = tmp_path / "checksums.sha256"
    external_manifest.write_text(f"{digest}  {payload.name}\n", encoding="utf-8")
    try:
        (root / "checksums.sha256").symlink_to(external_manifest)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"file symlinks unavailable: {exc}")
    with pytest.raises(FrozenFixtureVerificationError, match="checksum path escapes bundle"):
        verify_checksum_manifest(root)


def test_checksum_verifier_keeps_manifest_symlink_loop_io_diagnostic(tmp_path: Path) -> None:
    manifest = tmp_path / "checksums.sha256"
    try:
        manifest.symlink_to(manifest.name)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"file symlinks unavailable: {exc}")
    with pytest.raises(FrozenFixtureVerificationError, match="failed to read"):
        verify_checksum_manifest(tmp_path)


def test_historical_importer_is_not_a_production_admission_api() -> None:
    import importlib

    from python.scenario import environment_substrate

    assert "import_arnis_environment_bundle" not in environment_substrate.__all__
    assert not hasattr(environment_substrate, "import_arnis_environment_bundle")
    # An old local __pycache__ directory can appear as an empty namespace.
    # The retired actual module must not be importable in either a checkout or archive.
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("python.scenario.environment_substrate.importers.arnis_bundle")
