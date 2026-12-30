"""Qualification of the actual room-only static artifact maintenance path."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from python.mechanisms.reference_physics import graph_identity_json, room_temperature_graph
from tools.maintenance import generate_reference_physics as generator
from tools.maintenance import room_temperature_artifact as artifact

ROOT = Path(__file__).resolve().parents[3]


def _run(out: Path, *, check: bool = False) -> subprocess.CompletedProcess:
    args = [sys.executable, "-S", "-B", "-m", "tools.maintenance.generate_reference_physics",
            "--room-artifact-dir", str(out)]
    if check:
        args.append("--check")
    return subprocess.run(args, cwd=ROOT, text=True, capture_output=True, check=False)


def _body_receipt(out: Path) -> tuple[bytes, bytes]:
    return (out / artifact.PRODUCT).read_bytes(), (out / artifact.RECEIPT).read_bytes()


def test_published_actual_compiler_product_and_source_receipt(tmp_path):
    out = tmp_path / "artifacts"
    result = _run(out)
    assert result.returncode == 0, result.stderr
    body, raw_receipt = _body_receipt(out)
    receipt = json.loads(raw_receipt)
    assert body == graph_identity_json(room_temperature_graph()).encode("utf-8")
    assert receipt["schema_version"] == "ef.room-temperature-definition-artifact.v1"
    assert receipt["key"] == {"namespace": "reference_physics", "local_id": "room_temperature",
                              "exact_version": "1"}
    assert receipt["product"]["digest"] == hashlib.sha256(body).hexdigest()
    assert receipt["product"]["size_bytes"] == len(body)
    assert receipt["product"]["profile"] == "raw-file-sha256.v1"
    assert "python/mechanisms/reference_physics.py" in receipt["sources"]
    assert "python/mechanisms/ports.py" in receipt["sources"]
    assert "python/composition/identity.py" in receipt["sources"]
    for path, facts in receipt["sources"].items():
        source = (ROOT / path).read_bytes()
        assert facts == {"profile": "raw-file-sha256.v1", "digest": hashlib.sha256(source).hexdigest(),
                         "size_bytes": len(source)}
    assert _run(out, check=True).returncode == 0
    assert _body_receipt(out) == (body, raw_receipt)
    assert _run(out).returncode == 0
    assert _body_receipt(out) == (body, raw_receipt)


@pytest.mark.parametrize("field,value", [
    ("schema_version", "wrong.v2"),
    ("owner_ref", "other.owner"),
    ("key", {"namespace": "reference_physics", "local_id": "other", "exact_version": "1"}),
    ("compatibility", {"media_type": "text/plain", "format_version": "wrong.v2"}),
    ("sources", {}),
    ("kind", "other.kind"),
])
def test_check_refuses_incompatible_source_artifact_receipt(tmp_path, field, value):
    artifact.publish_room_artifact(tmp_path)
    path = tmp_path / artifact.RECEIPT
    document = json.loads(path.read_bytes())
    document[field] = value
    bad = json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
    path.write_bytes(bad)
    assert generator.main(["--room-artifact-dir", str(tmp_path), "--check"]) == 1
    assert path.read_bytes() == bad


def test_check_rejects_tampered_body_and_reissued_receipt(tmp_path):
    artifact.publish_room_artifact(tmp_path)
    product = tmp_path / artifact.PRODUCT
    receipt = tmp_path / artifact.RECEIPT
    body = product.read_bytes() + b"\n"
    product.write_bytes(body)
    with pytest.raises(ValueError, match="product byte identity"):
        artifact.check_room_artifact(tmp_path)
    forged = json.loads(receipt.read_bytes())
    forged["product"]["digest"] = hashlib.sha256(body).hexdigest()
    forged["product"]["size_bytes"] = len(body)
    receipt.write_bytes(json.dumps(forged, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    with pytest.raises(ValueError, match="receipt mismatch"):
        artifact.check_room_artifact(tmp_path)
    assert product.read_bytes() == body


@pytest.mark.parametrize("name", [artifact.PRODUCT, artifact.RECEIPT])
def test_room_replacement_keeps_selected_source_independent(tmp_path, monkeypatch, name):
    source_root = tmp_path / "inventory"
    for relative in artifact._SOURCE_PATHS:
        target = source_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, target)
    monkeypatch.setattr(artifact, "_SOURCE_ROOT", source_root)
    out = source_root / "published"
    out.mkdir()
    source = source_root / "python/mechanisms/reference_physics.py"
    try:
        (out / name).hardlink_to(source)
    except OSError:
        pytest.skip("Hard links are unavailable on this filesystem")
    with pytest.raises(ValueError, match="alias selected input"):
        artifact.publish_room_artifact(out)
    assert list(out.iterdir()) == [out / name] and (out / name).samefile(source)
    independent = source_root / "separate"
    artifact.publish_room_artifact(independent)
    assert artifact.read_verified_room_artifact(independent).data == (independent / artifact.PRODUCT).read_bytes()


def test_check_refuses_changed_selected_source_inventory(tmp_path, monkeypatch):
    out = tmp_path / "out"
    artifact.publish_room_artifact(out)
    before = _body_receipt(out)
    # Exercise the source freshness boundary without rewriting the actual
    # authoring module/imported compiler or claiming a fake alternate build.
    copy = tmp_path / "inventory"
    for name in json.loads(before[1])["sources"]:
        target = copy / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    source = copy / "python/mechanisms/reference_physics.py"
    source.write_bytes(source.read_bytes() + b"\n")
    monkeypatch.setattr(artifact, "_SOURCE_ROOT", copy)
    with pytest.raises(ValueError, match="receipt mismatch"):
        artifact.check_room_artifact(out)
    assert _body_receipt(out) == before


def test_room_path_has_no_other_generation_or_header_rewrite(tmp_path, monkeypatch):
    def unexpected():
        raise AssertionError("default generator must not run for room-only artifacts")

    monkeypatch.setattr(generator, "render_header", unexpected)
    unrelated = tmp_path / "keep.txt"
    unrelated.write_bytes(b"unchanged")
    assert generator.main(["--room-artifact-dir", str(tmp_path)]) == 0
    assert generator.main(["--room-artifact-dir", str(tmp_path), "--check"]) == 0
    assert unrelated.read_bytes() == b"unchanged"
    (tmp_path / artifact.RECEIPT).unlink()
    assert generator.main(["--room-artifact-dir", str(tmp_path), "--check"]) == 1
    assert not (tmp_path / artifact.RECEIPT).exists()


def test_actual_header_owner_consumes_verified_product_and_generates_review_fragment(tmp_path):
    out = tmp_path / "artifacts"
    assert _run(out).returncode == 0
    product_before = _body_receipt(out)
    header_before = generator.OUTPUT_PATH.read_bytes()
    fragment = tmp_path / "room-identity.inc"
    command = [sys.executable, "-S", "-B", "-m", "tools.maintenance.generate_reference_physics",
               "--room-artifact-dir", str(out)]
    checked = subprocess.run([*command, "--check", "--check-room-header"], cwd=ROOT,
                             text=True, capture_output=True, check=False)
    assert checked.returncode == 0, checked.stderr
    result = subprocess.run([*command, "--room-header-out", str(fragment)], cwd=ROOT,
                            text=True, capture_output=True, check=False)
    assert result.returncode == 0, result.stderr
    block = fragment.read_bytes()
    # Compare the actual checked-in room region, independently of the new
    # block builder. Only the three existing room declarations are generated.
    start = header_before.index(b"inline constexpr std::string_view kRoomGraphId =")
    end = header_before.index(b"inline constexpr std::string_view ",
                              header_before.index(b"inline constexpr std::string_view kRoomGraphJson =") + 1)
    assert block == header_before[start:end]
    literals = re.findall(rb'R"EFREF\((.*?)\)EFREF"', block, flags=re.DOTALL)
    assert literals[0] == b"reference_physics.room_temperature.v1"
    assert literals[1] == hashlib.sha256(product_before[0]).hexdigest().encode("ascii")
    assert b"".join(literals[2:]) == product_before[0]
    assert generator.OUTPUT_PATH.read_bytes() == header_before
    assert _body_receipt(out) == product_before
    # Explicit new-file output only: never overwrite an existing review file.
    repeat = subprocess.run([*command, "--room-header-out", str(fragment)], cwd=ROOT,
                            text=True, capture_output=True, check=False)
    assert repeat.returncode != 0
    assert fragment.read_bytes() == block


def test_verified_body_is_unique_read_snapshot_consumed_without_recompile(tmp_path, monkeypatch):
    artifact.publish_room_artifact(tmp_path)
    path = tmp_path / artifact.PRODUCT
    read_bytes = Path.read_bytes
    product_reads = []

    def capture_body(self):
        body = read_bytes(self)
        if self == path:
            product_reads.append(body)
        return body

    monkeypatch.setattr(Path, "read_bytes", capture_body)
    verified = artifact.read_verified_room_artifact(tmp_path)
    assert len(product_reads) == 1 and verified.data is product_reads[0]
    # The downstream check does not traverse the product path again and does
    # not call the compiler, even after the source file's bytes are changed.
    path.write_bytes(b"unverified replacement")

    def unexpected(*args, **kwargs):
        raise AssertionError("no recompilation/default generation after verified handoff")

    monkeypatch.setattr(artifact, "_compile", unexpected)
    monkeypatch.setattr(generator, "render_header", unexpected)
    monkeypatch.setattr(generator, "room_temperature_graph", unexpected)
    assert generator.check_room_identity_header(verified)
    assert len(product_reads) == 1


def test_room_header_source_verifier_refuses_before_consumer(tmp_path, monkeypatch):
    artifact.publish_room_artifact(tmp_path)
    (tmp_path / artifact.PRODUCT).write_bytes(b"wrong product")
    fragment = tmp_path / "fragment.inc"

    def unexpected(*args, **kwargs):
        raise AssertionError("unverified bytes must not reach header owner")

    monkeypatch.setattr(generator, "check_room_identity_header", unexpected)
    assert generator.main(["--room-artifact-dir", str(tmp_path), "--check", "--check-room-header"]) == 1
    assert generator.main(["--room-artifact-dir", str(tmp_path), "--room-header-out", str(fragment)]) == 1
    assert not fragment.exists()


@pytest.mark.parametrize("change", ["room", "duplicate", "truncated", "mixed-newlines"])
def test_room_header_owner_refuses_changed_room_region_without_write(tmp_path, monkeypatch, change):
    artifact.publish_room_artifact(tmp_path)
    header = generator.OUTPUT_PATH.read_bytes()
    block_start = header.index(b"inline constexpr std::string_view kRoomGraphId =")
    json_start = header.index(b"inline constexpr std::string_view kRoomGraphJson =")
    block_end = header.index(b"inline constexpr std::string_view ", json_start + 1)
    if change == "room":
        actual = header[:block_start] + header[block_start:].replace(b"kRoomGraphId", b"kRoomGraphXx", 1)
    elif change == "duplicate":
        actual = header + header[block_start:block_end]
    elif change == "truncated":
        actual = header[:block_end]
    else:
        # This is an owner-generated header formatting invariant, not a
        # qualification of any unrelated definition's contents.
        actual = header.replace(b"\n", b"\r\n", 1)
    test_header = tmp_path / "test-header.h"
    test_header.write_bytes(actual)
    monkeypatch.setattr(generator, "OUTPUT_PATH", test_header)
    dest = tmp_path / "fragment.inc"
    assert generator.main(["--room-artifact-dir", str(tmp_path), "--check", "--check-room-header"]) == 1
    assert generator.main(["--room-artifact-dir", str(tmp_path), "--room-header-out", str(dest)]) == 1
    assert test_header.read_bytes() == actual
    assert not dest.exists()


def test_room_header_consumer_supports_existing_crlf_policy_and_legacy_check(tmp_path, monkeypatch):
    artifact.publish_room_artifact(tmp_path)
    assert artifact.check_room_artifact(tmp_path) is None  # legacy check-only return
    header = generator.OUTPUT_PATH.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    test_header = tmp_path / "crlf.h"
    test_header.write_bytes(header)
    monkeypatch.setattr(generator, "OUTPUT_PATH", test_header)
    dest = tmp_path / "room.inc"
    assert generator.main(["--room-artifact-dir", str(tmp_path), "--check", "--check-room-header"]) == 0
    assert generator.main(["--room-artifact-dir", str(tmp_path), "--room-header-out", str(dest)]) == 0
    block = dest.read_bytes()
    assert block in header and b"\r\n" in block and b"\n" not in block.replace(b"\r\n", b"")
    assert test_header.read_bytes() == header


@pytest.mark.parametrize("args", [
    ["--check-room-header"], ["--check", "--check-room-header"],
    ["--room-header-out", "fragment.inc"],
    ["--room-artifact-dir", "unused", "--check", "--room-header-out", "fragment.inc"],
])
def test_room_header_options_refuse_ambiguous_default_paths(args):
    with pytest.raises(SystemExit) as error:
        generator.main(args)
    assert error.value.code == 2


def test_room_review_fragment_staged_write_failure_leaves_no_partial_output(tmp_path, monkeypatch):
    artifact.publish_room_artifact(tmp_path)
    before = _body_receipt(tmp_path)
    header_before = generator.OUTPUT_PATH.read_bytes()
    fragment = tmp_path / "review.inc"
    write_bytes = Path.write_bytes

    def fail_staged_write(self, data):
        if self.name == fragment.name and self.parent.name == "stage":
            write_bytes(self, data[:7])
            raise OSError("injected partial staged write")
        return write_bytes(self, data)

    monkeypatch.setattr(Path, "write_bytes", fail_staged_write)
    assert generator.main(["--room-artifact-dir", str(tmp_path), "--room-header-out", str(fragment)]) == 1
    assert not fragment.exists()
    assert sorted(path.name for path in tmp_path.iterdir()) == sorted((artifact.PRODUCT, artifact.RECEIPT))
    assert _body_receipt(tmp_path) == before
    assert generator.OUTPUT_PATH.read_bytes() == header_before


def test_content_binding_adapter_never_discards_explicit_native_artifact(tmp_path):
    from python.content.capability_bundles.bindings_adapter import _to_mechanism_binding

    artifact.publish_room_artifact(tmp_path)
    verified = artifact.read_verified_room_artifact(tmp_path)
    # Content mapping conversion must refuse rather than ignore the optional
    # native-only artifact field; the detached bytes use explicit native DTO.
    with pytest.raises(ValueError, match="explicit native binding handoff"):
        _to_mechanism_binding(object(), {"compiled_definition_artifact": verified.data})


def test_native_artifact_transport_rejects_wrong_graph_id(tmp_path):
    from dataclasses import replace

    artifact.publish_room_artifact(tmp_path)
    verified = artifact.read_verified_room_artifact(tmp_path)
    forged = replace(verified, graph_id="other.graph")
    with pytest.raises(ValueError, match="room artifact graph identity mismatch"):
        forged.to_native_artifact(object())


def test_pinned_room_history_feeds_header_without_recompilation(tmp_path, monkeypatch):
    out = tmp_path / "published"
    pin = artifact.publish_room_artifact(out)
    body, receipt = _body_receipt(out)
    assert pin == hashlib.sha256(receipt).hexdigest()
    monkeypatch.setattr(artifact, "_SOURCE_ROOT", tmp_path / "unavailable")
    with pytest.raises(FileNotFoundError):
        artifact.read_verified_room_artifact(out)
    monkeypatch.setattr(artifact, "_compile", lambda: pytest.fail("historical read recompiled"))
    selected = ["--room-artifact-dir", str(out), "--room-receipt-sha256", pin]
    with pytest.raises(SystemExit):
        generator.main(selected)
    assert generator.main([*selected, "--check", "--check-room-header"]) == 0
    fragment = tmp_path / "history.inc"
    assert generator.main([*selected, "--room-header-out", str(fragment)]) == 0
    saved = artifact.read_pinned_room_artifact(out, expected_receipt_sha256=pin)
    (out / artifact.PRODUCT).write_bytes(body + b" ")
    assert generator.main([*selected, "--check"]) == 1
    assert saved.data == body and generator.check_room_identity_header(saved) == fragment.read_bytes()


@pytest.mark.parametrize("change", ["pin", "source", "count", "profile", "extra", "path", "key", "schema", "duplicate"])
def test_pinned_room_history_rejects_incomplete_or_incompatible_publications(tmp_path, change):
    pin = artifact.publish_room_artifact(tmp_path)
    body, receipt = _body_receipt(tmp_path)
    data = json.loads(receipt)
    source = next(iter(data["sources"]))
    if change == "source":
        del data["sources"][source]
    elif change == "count":
        data["sources"][source]["size_bytes"] = True
    elif change == "profile":
        data["sources"][source]["profile"] = "semantic-json"
    elif change == "extra":
        data["redistribution_authorized"] = True
    elif change == "path":
        data["product"]["file"] = "../outside"
    elif change == "key":
        data["key"]["exact_version"] = "2"
    elif change == "schema":
        graph = json.loads(body)
        graph["schema_version"] = "unadmitted"
        body = artifact.encode_codepoint_finite_json_bytes(graph)
        data["product"].update(size_bytes=len(body), digest=hashlib.sha256(body).hexdigest())
        (tmp_path / artifact.PRODUCT).write_bytes(body)
    raw = artifact.encode_codepoint_finite_json_bytes(data)
    if change == "duplicate":
        raw = b'{"sources":{},' + raw[1:]
    (tmp_path / artifact.RECEIPT).write_bytes(raw)
    expected = "0" * 64 if change == "pin" else hashlib.sha256(raw).hexdigest()
    assert expected != pin
    with pytest.raises(ValueError):
        artifact.read_pinned_room_artifact(tmp_path, expected_receipt_sha256=expected)
