"""Preserve evidence obligations of the retired CLI for the two frozen fixtures."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from python.composition.byte_facts import raw_file_facts
from tests.scenario import frozen_arnis_fixture_evidence as frozen_evidence
from tests.scenario.frozen_arnis_import_evidence import import_arnis_environment_bundle
from tests.scenario.frozen_arnis_fixture_evidence import (
    FROZEN_CHECKSUM_ENVELOPE_SHA256,
    FrozenFixtureVerificationError,
    verify_checksum_manifest,
    verify_frozen_descriptor,
    verify_pinned_file,
    verify_retained_bundle,
)


_ROOT = Path(__file__).parent / "fixtures" / "environment_substrate" / "arnis_bundle_v1"
@pytest.mark.parametrize("name", list(FROZEN_CHECKSUM_ENVELOPE_SHA256))
def test_frozen_checksum_envelope_and_source_pin(name: str) -> None:
    fixture = _ROOT / name
    bundle = fixture / "expected"
    assert len(verify_checksum_manifest(bundle, manifest_sha256=FROZEN_CHECKSUM_ENVELOPE_SHA256[name])) == 7
    request = json.loads((fixture / "request.json").read_text(encoding="utf-8"))
    source = request["source_input"]
    verify_pinned_file(fixture, source["path"], source["sha256"], source["byte_length"])


def test_verify_bundle_reports_retained_continuous_identity() -> None:
    fixture = _ROOT / "chicago_river_phase1"
    bundle = fixture / "expected"
    result = import_arnis_environment_bundle(bundle)
    verification = verify_retained_bundle(
        bundle, result, request_path=fixture / "request.json",
        manifest_sha256=FROZEN_CHECKSUM_ENVELOPE_SHA256[fixture.name],
    )
    assert verification["valid"] is True
    assert verification["object_count"] == 511
    assert verification["bundle_digest_sha256"] == (
        "524064a993f83bd1c25c6b5b039ba2ee5c11fd5fae3a9a3cb9a8d617a609571d"
    )


@pytest.fixture
def retained_document(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Exercise the envelope/descriptor join with neutral synthetic payloads."""
    descriptor = tmp_path / "bundle.json"
    payload = tmp_path / "document.bin"
    request = tmp_path / "request.json"
    generator = {
        "id": "document-source",
        "exporter_patch_id": "0001-cmo-continuous-bundle-export-v1",
        "exporter_patch_sha256": "26536836d46aa7bc3e03da3449b4c52391f096527ab58f365d5dd4b96b9052ee",
    }
    descriptor_bytes = json.dumps({
        "lineage": {"contract": "arnis_continuous_metric.v1"},
        "generator": generator,
    }).encode("utf-8")
    descriptor.write_bytes(descriptor_bytes)
    payload_bytes = b"example\r\n\x00" * 120000
    payload.write_bytes(payload_bytes)
    descriptor_digest = hashlib.sha256(descriptor_bytes).hexdigest()
    payload_digest = hashlib.sha256(payload_bytes).hexdigest()
    envelope = f"{descriptor_digest}  {descriptor.name}\n{payload_digest}  {payload.name}\n".encode("utf-8")
    (tmp_path / "checksums.sha256").write_bytes(envelope)
    request.write_text(json.dumps({"generator": {"id": generator["id"]}}), encoding="utf-8")
    monkeypatch.setattr(frozen_evidence, "_FROZEN_ENVELOPE_MEMBERS", {descriptor.name, payload.name})
    result = SimpleNamespace(
        valid=True,
        bundle_digest_sha256=descriptor_digest,
        manifest=SimpleNamespace(objects=[], manifest_id="sample"),
    )
    return descriptor, payload, request, result, hashlib.sha256(envelope).hexdigest()


def test_retained_descriptor_uses_verified_bytes_after_path_change(
    retained_document, monkeypatch: pytest.MonkeyPatch,
) -> None:
    descriptor, payload, request, result, pin = retained_document

    def mutate_after_payload_hash(path: Path) -> tuple[str, int]:
        # The JSON descriptor alone is retained; ordinary payloads are streamed.
        assert path == payload.resolve()
        facts = raw_file_facts(path)
        descriptor.write_bytes(b'{"changed": true}')
        return facts

    monkeypatch.setattr(frozen_evidence, "raw_file_facts", mutate_after_payload_hash)
    verification = verify_retained_bundle(descriptor.parent, result, request_path=request, manifest_sha256=pin)
    assert verification["valid"] is True
    assert verification["bundle_digest_sha256"] == result.bundle_digest_sha256
    assert descriptor.read_bytes() == b'{"changed": true}'


def test_retained_descriptor_rejects_unbound_result_digest(retained_document) -> None:
    descriptor, _, request, result, pin = retained_document
    # The request itself has no digest assertion; the envelope must independently
    # require the reported result to bind the same checked descriptor.
    result.bundle_digest_sha256 = "0" * 64
    with pytest.raises(FrozenFixtureVerificationError, match="result digest differs"):
        verify_retained_bundle(descriptor.parent, result, request_path=request, manifest_sha256=pin)


def test_pinned_descriptor_handoff_owns_the_authenticated_bytes(retained_document) -> None:
    descriptor, _, _, result, pin = retained_document
    expected = descriptor.read_bytes()
    checksums, snapshot = verify_frozen_descriptor(descriptor.parent, manifest_sha256=pin)
    descriptor.write_bytes(b'{"replacement": true}')
    assert snapshot.data == expected
    assert snapshot.sha256 == checksums[descriptor.name] == result.bundle_digest_sha256


def test_retained_descriptor_rejects_tampered_snapshot(retained_document) -> None:
    descriptor, _, request, result, pin = retained_document
    descriptor.write_bytes(b"not the pinned descriptor")
    with pytest.raises(FrozenFixtureVerificationError, match="checksum mismatch"):
        verify_retained_bundle(descriptor.parent, result, request_path=request, manifest_sha256=pin)


def test_retained_descriptor_request_checks_still_use_authenticated_metadata(retained_document) -> None:
    descriptor, _, request, result, pin = retained_document
    request.write_text('{"generator": {"id": "different-source"}}', encoding="utf-8")
    with pytest.raises(FrozenFixtureVerificationError, match="generator mismatch for id"):
        verify_retained_bundle(descriptor.parent, result, request_path=request, manifest_sha256=pin)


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
