"""Preserve evidence obligations of the retired CLI for the two frozen fixtures."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest

from echelon_forge_sdk.composition.byte_facts import raw_file_facts
from tests.scenario import frozen_arnis_fixture_evidence as frozen_evidence
from tests.scenario.frozen_arnis_fixture_evidence import (
    FROZEN_CHECKSUM_ENVELOPE_SHA256,
    FROZEN_FILE_PINS,
    FrozenFixtureVerificationError,
    verify_checksum_manifest,
    verify_frozen_population,
    verify_pinned_file,
)


_ROOT = Path(__file__).parent / "fixtures" / "environment_substrate" / "arnis_bundle_v1"
@pytest.mark.parametrize("name", list(FROZEN_CHECKSUM_ENVELOPE_SHA256))
def test_frozen_checksum_envelope_and_source_pin(name: str) -> None:
    evidence = verify_frozen_population(name)
    bundle = evidence.root / "expected"
    assert len(verify_checksum_manifest(bundle, manifest_sha256=FROZEN_CHECKSUM_ENVELOPE_SHA256[name])) == 7
    source = evidence.json("request.json")["source_input"]
    assert (source["sha256"], source["byte_length"]) == FROZEN_FILE_PINS[name][source["path"]]


@pytest.mark.parametrize("name", tuple(FROZEN_FILE_PINS))
def test_named_population_checks_all_31_original_files_and_relocated_exact_copies(tmp_path, name):
    original = verify_frozen_population(name)
    target = tmp_path / "neutral-relocation"
    shutil.copytree(original.root, target)
    relocated = verify_frozen_population(name, fixture_root=target)
    assert len(FROZEN_FILE_PINS[name]) == (13 if name == "chicago_river_phase1" else 18)
    assert sum(len(files) for files in FROZEN_FILE_PINS.values()) == 31
    assert {key: item.data for key, item in original.snapshots.items()} == {
        key: item.data for key, item in relocated.snapshots.items()
    }
    with pytest.raises(FrozenFixtureVerificationError, match="unknown frozen population"):
        verify_frozen_population("arbitrary", fixture_root=target)
    with pytest.raises(KeyError):
        relocated.json("not-selected.json")


@pytest.fixture
def chicago_copy(tmp_path):
    root = tmp_path / "frozen"
    shutil.copytree(_ROOT / "chicago_river_phase1", root)
    return root


def test_named_population_retains_confined_alias_by_literal_label(chicago_copy):
    original = verify_frozen_population("chicago_river_phase1", fixture_root=chicago_copy)
    envelope = chicago_copy / "expected/checksums.sha256"
    alias_target = chicago_copy / "expected/envelope.bytes"
    # Both move endpoints are in the verified disposable fixture copy.
    assert envelope.resolve().is_relative_to(chicago_copy.resolve())
    assert alias_target.resolve().is_relative_to(chicago_copy.resolve())
    envelope.rename(alias_target)
    try:
        envelope.symlink_to(alias_target.name)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"file symlinks unavailable: {exc}")
    aliased = verify_frozen_population("chicago_river_phase1", fixture_root=chicago_copy)
    assert {label: item.data for label, item in aliased.snapshots.items()} == {
        label: item.data for label, item in original.snapshots.items()
    }


def test_named_population_consumes_same_descriptor_snapshot_after_path_change(chicago_copy, monkeypatch):
    descriptor = chicago_copy / "expected/bundle.json"
    original_bytes = descriptor.read_bytes()
    read = frozen_evidence.read_raw_file_snapshot
    reads = []

    def replace_after_read(path):
        snapshot = read(path)
        if path == descriptor.resolve():
            reads.append(path)
            descriptor.write_bytes(b'{"replacement": true}')
        return snapshot

    monkeypatch.setattr(frozen_evidence, "read_raw_file_snapshot", replace_after_read)
    evidence = verify_frozen_population("chicago_river_phase1", fixture_root=chicago_copy)
    assert reads == [descriptor.resolve()]
    assert evidence.snapshots["expected/bundle.json"].data == original_bytes
    assert evidence.json("expected/bundle.json")["generator"]["id"] == "arnis"
    assert descriptor.read_bytes() == b'{"replacement": true}'


@pytest.mark.parametrize("relative", [
    "expected/bundle.json", "expected/vectors/roads.cmo.json", "request.json",
    "expected/rasters/elevation.f32le", "expected/checksums.sha256", "input/osm_extract_20260715.json",
])
def test_named_population_rejects_changed_original_before_any_json_decode(chicago_copy, relative, monkeypatch):
    path = chicago_copy / relative
    data = path.read_bytes()
    path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    def unexpected_json(*args, **kwargs):
        pytest.fail("modified originals must fail on bytes before interpretation")
    monkeypatch.setattr(frozen_evidence.json, "loads", unexpected_json)
    with pytest.raises(FrozenFixtureVerificationError, match="checksum mismatch"):
        verify_frozen_population("chicago_river_phase1", fixture_root=chicago_copy)


def test_named_population_rejects_self_consistently_resealed_descriptor(chicago_copy):
    path = chicago_copy / "expected/bundle.json"
    path.write_bytes(b'{"lineage": {"contract": "arnis_continuous_metric.v1"}}')
    envelope = chicago_copy / "expected/checksums.sha256"
    old = FROZEN_FILE_PINS["chicago_river_phase1"]["expected/bundle.json"][0]
    envelope.write_bytes(envelope.read_bytes().replace(old.encode(), hashlib.sha256(path.read_bytes()).hexdigest().encode()))
    with pytest.raises(FrozenFixtureVerificationError, match="checksum mismatch"):
        verify_frozen_population("chicago_river_phase1", fixture_root=chicago_copy)


def test_named_population_rejects_missing_original_resource(chicago_copy):
    path = chicago_copy / "expected/rasters/elevation.f32le"
    # Verify the exact disposable copy target before moving it.
    assert path.resolve().is_relative_to(chicago_copy.resolve())
    assert path.name == "elevation.f32le"
    path.rename(path.with_suffix(".missing"))
    with pytest.raises(FileNotFoundError):
        verify_frozen_population("chicago_river_phase1", fixture_root=chicago_copy)


def test_named_population_rejects_truncated_original_resource(chicago_copy):
    path = chicago_copy / "expected/rasters/elevation.f32le"
    path.write_bytes(path.read_bytes()[:-1])
    with pytest.raises(FrozenFixtureVerificationError, match="checksum mismatch"):
        verify_frozen_population("chicago_river_phase1", fixture_root=chicago_copy)


def test_named_population_rejects_external_symlink_even_with_identical_pinned_bytes(chicago_copy):
    path = chicago_copy / "expected/rasters/elevation.f32le"
    assert path.resolve().is_relative_to(chicago_copy.resolve())
    assert path.name == "elevation.f32le"
    path.rename(path.with_suffix(".backup"))
    try:
        path.symlink_to(_ROOT / "chicago_river_phase1/expected/rasters/elevation.f32le", target_is_directory=False)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"file symlinks unavailable: {exc}")
    with pytest.raises(FrozenFixtureVerificationError, match="checksum path escapes bundle"):
        verify_frozen_population("chicago_river_phase1", fixture_root=chicago_copy)


def test_pinned_file_rejects_changed_input(tmp_path: Path) -> None:
    original = tmp_path / "original.bin"
    original.write_bytes(b"original")
    pin = raw_file_facts(original)
    original.write_bytes(b"modified")
    with pytest.raises(FrozenFixtureVerificationError, match="frozen source input"):
        verify_pinned_file(tmp_path, original.name, *pin)


@pytest.mark.parametrize("reference", ["absolute", "relative", "symlink"])
def test_pinned_source_rejects_matching_bytes_outside_fixture(tmp_path: Path, reference: str) -> None:
    root = tmp_path / "fixture"
    root.mkdir()
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"neutral source")
    if reference == "absolute":
        label = outside.as_posix()
    elif reference == "relative":
        label = "../outside.bin"
    else:
        label = "link.bin"
        try:
            (root / label).symlink_to(outside)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f"file symlinks unavailable: {exc}")
    with pytest.raises(FrozenFixtureVerificationError, match="frozen source input path escapes fixture root"):
        verify_pinned_file(root, label, *raw_file_facts(outside))


def test_pinned_checksum_envelope_rejects_self_consistent_replacement(tmp_path: Path) -> None:
    member = tmp_path / "member.bin"
    member.write_bytes(b"original")
    envelope = tmp_path / "checksums.sha256"
    envelope.write_text(f"{raw_file_facts(member)[0]}  {member.name}\n", encoding="utf-8")
    pin, _ = raw_file_facts(envelope)
    member.write_bytes(b"replacement")
    envelope.write_text(f"{raw_file_facts(member)[0]}  {member.name}\n", encoding="utf-8")
    with pytest.raises(FrozenFixtureVerificationError, match="frozen checksum envelope digest mismatch"):
        verify_checksum_manifest(tmp_path, manifest_sha256=pin)


def test_pinned_checksum_envelope_decodes_the_same_verified_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    member = tmp_path / "member.bin"
    member.write_bytes(b"original\r\n\x00")
    digest, _ = raw_file_facts(member)
    envelope = tmp_path / "checksums.sha256"
    envelope.write_bytes(f"{digest}  {member.name}\r\n".encode("utf-8"))
    pin, _ = raw_file_facts(envelope)
    read_bytes = Path.read_bytes
    reads = 0

    def replace_after_read(path: Path) -> bytes:
        nonlocal reads
        data = read_bytes(path)
        if path == envelope.resolve():
            reads += 1
            envelope.write_bytes(b"replacement")
        return data

    monkeypatch.setattr(Path, "read_bytes", replace_after_read)
    assert verify_checksum_manifest(tmp_path, manifest_sha256=pin) == {member.name: digest}
    assert reads == 1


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
