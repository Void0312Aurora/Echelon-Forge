"""Actual persistent ordinary recording transfer and read-only report handoff."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from tools.maintenance import artifact_publication
from tools.maintenance.room_temperature_recording import (
    DIGEST_NAME,
    RECORDING_NAME,
    compare_room_recordings,
    copy_room_recording,
    load_saved_room_recording,
    restore_room_recording,
    save_room_recording,
)

ROOT = Path(__file__).resolve().parents[3]
RECORDING_TOOL = "tools.maintenance.room_temperature_recording"
REPORT_TOOL = "tools.maintenance.room_temperature_report"


def _recording(source_id="ordinary-building", revision=3, *, first=12, second=28):
    return {
        "schema_version": "room_temperature_snapshot.v1",
        "source_id": source_id,
        "revision": revision,
        "rooms": [
            {"room_id": "north-room", "temperature_c": first},
            {"room_id": "south-room", "temperature_c": second},
        ],
    }


def _raw(document, *, indent=2):
    return (json.dumps(document, indent=indent) + "\n").encode("utf-8")


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _cli(module, *args):
    return subprocess.run(
        [sys.executable, "-S", "-B", "-m", module, *map(str, args)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def _successful(module, *args):
    result = _cli(module, *args)
    assert result.returncode == 0, result.stderr
    assert not result.stderr
    return json.loads(result.stdout)


def _refused(module, *args, message):
    result = _cli(module, *args)
    assert result.returncode != 0
    assert not result.stdout and message in result.stderr


def _archive(tmp_path, document=None, *, name="archive", indent=2):
    raw = _raw(_recording() if document is None else document, indent=indent)
    source = tmp_path / f"{name}.input.json"
    source.write_bytes(raw)
    archive = tmp_path / name
    digest = _digest(raw)
    save_room_recording(source, archive, expected_sha256=digest)
    return archive, digest, raw


def test_real_cli_save_restore_copy_and_report_without_original_source(tmp_path):
    raw = _raw(_recording())
    source = tmp_path / "original.json"
    source.write_bytes(raw)
    digest = _digest(raw)
    archive = tmp_path / "saved"
    result = _successful(RECORDING_TOOL, "save", source, "--sha256", digest, "--out", archive)
    assert result["source"] == {
        "source_id": "ordinary-building", "revision": 3, "sha256": digest, "size_bytes": len(raw),
    }
    assert source.read_bytes() == raw
    assert (archive / RECORDING_NAME).read_bytes() == raw
    assert (archive / DIGEST_NAME).read_bytes() == (digest + "\n").encode("ascii")
    source.unlink()

    report = _successful(
        REPORT_TOOL, archive, "--archive", "--expect-sha256", digest,
        "--expect-source", "ordinary-building", "--expect-revision", "3",
    )
    assert report["source"] == result["source"]
    assert report["derived"] == {"room_count": 2, "mean_temperature_c": 20.0}
    restored = tmp_path / "restored" / "recording.json"
    _successful(RECORDING_TOOL, "restore", archive, "--sha256", digest, "--out", restored)
    assert restored.read_bytes() == raw
    assert _successful(REPORT_TOOL, restored, "--expect-sha256", digest) == report

    copied = tmp_path / "copied"
    _successful(RECORDING_TOOL, "copy", archive, "--sha256", digest, "--out", copied)
    assert copied != archive
    assert (copied / RECORDING_NAME).read_bytes() == raw
    assert (copied / DIGEST_NAME).read_bytes() == (digest + "\n").encode("ascii")
    comparison = _successful(
        RECORDING_TOOL, "compare", archive, copied,
        "--left-sha256", digest, "--right-sha256", digest,
    )
    assert comparison["same_exact_bytes"]
    assert comparison["same_source_label_and_revision"]
    assert comparison["same_ordered_observations"]

    # Copy is independently retained, not an alias or relabelled identity.
    (archive / RECORDING_NAME).write_bytes(raw + b" ")
    assert _successful(REPORT_TOOL, copied, "--archive", "--expect-sha256", digest) == report
    assert restored.read_bytes() == raw
    _refused(REPORT_TOOL, archive, "--archive", "--expect-sha256", digest, message="digest")


def test_static_comparison_distinguishes_raw_labels_and_observations(tmp_path):
    left, left_digest, _ = _archive(tmp_path, name="left")
    rescaled, rescaled_digest, _ = _archive(tmp_path, name="reserialized", indent=None)
    report = compare_room_recordings(
        left, rescaled, left_sha256=left_digest, right_sha256=rescaled_digest,
    )
    assert not report["same_exact_bytes"]
    assert report["same_source_label_and_revision"] and report["same_ordered_observations"]

    # Equal labels (and even equal mean) do not imply the same room observations.
    other, other_digest, _ = _archive(
        tmp_path, _recording(first=16, second=24), name="other",
    )
    report = compare_room_recordings(
        left, other, left_sha256=left_digest, right_sha256=other_digest,
    )
    assert not report["same_exact_bytes"]
    assert report["same_source_label_and_revision"] and not report["same_ordered_observations"]
    different, different_digest, _ = _archive(
        tmp_path, _recording(source_id="different-building", revision=4), name="different",
    )
    report = compare_room_recordings(
        left, different, left_sha256=left_digest, right_sha256=different_digest,
    )
    assert not report["same_exact_bytes"]
    assert not report["same_source_label_and_revision"] and report["same_ordered_observations"]
    reordered = _recording()
    reordered["rooms"].reverse()
    reordered_archive, reordered_digest, _ = _archive(tmp_path, reordered, name="reordered")
    report = compare_room_recordings(
        left, reordered_archive, left_sha256=left_digest, right_sha256=reordered_digest,
    )
    assert report["same_source_label_and_revision"] and not report["same_ordered_observations"]
    _refused(
        RECORDING_TOOL, "compare", left, reordered_archive,
        "--left-sha256", left_digest, "--right-sha256", left_digest, message="digest",
    )


@pytest.mark.parametrize("damage", ["payload", "sidecar", "both", "missing"])
def test_saved_pair_refused_when_not_independently_pinned(tmp_path, damage):
    archive, digest, raw = _archive(tmp_path)
    if damage in {"payload", "both"}:
        (archive / RECORDING_NAME).write_bytes(raw + b" ")
    if damage in {"sidecar", "both"}:
        (archive / DIGEST_NAME).write_bytes((_digest(raw + b" ") + "\n").encode("ascii"))
    if damage == "missing":
        (archive / DIGEST_NAME).unlink()
    restored = tmp_path / "restored.json"
    copied = tmp_path / "copied"
    with pytest.raises(ValueError, match="digest"):
        restore_room_recording(archive, restored, expected_sha256=digest)
    with pytest.raises(ValueError, match="digest"):
        copy_room_recording(archive, copied, expected_sha256=digest)
    assert not restored.exists() and not copied.exists()
    _refused(REPORT_TOOL, archive, "--archive", "--expect-sha256", digest, message="digest")


def test_report_rejects_missing_pin_and_mismatched_recorded_labels(tmp_path):
    archive, digest, _ = _archive(tmp_path)
    _refused(REPORT_TOOL, archive, "--archive", message="requires --expect-sha256")
    _refused(
        REPORT_TOOL, archive, "--archive", "--expect-sha256", digest,
        "--expect-source", "different-building", message="source_id",
    )
    _refused(
        REPORT_TOOL, archive, "--archive", "--expect-sha256", digest,
        "--expect-revision", "4", message="revision",
    )
    _refused(REPORT_TOOL, archive / RECORDING_NAME, "--expect-sha256", "0" * 64, message="digest")


def test_digest_pin_does_not_make_a_report_an_authoritative_original(tmp_path):
    report = {
        "schema_version": "room_temperature_readout.v1",
        "source": {"source_id": "ordinary-building", "revision": 3},
        "derived": {"mean_temperature_c": 20.0},
    }
    fake_bytes = _raw(report)
    digest = _digest(fake_bytes)
    input_path = tmp_path / "display.json"
    input_path.write_bytes(fake_bytes)
    new_archive = tmp_path / "not-an-archive"
    with pytest.raises(ValueError, match="recording, not a generated readout"):
        save_room_recording(input_path, new_archive, expected_sha256=digest)
    assert not new_archive.exists()

    crafted = tmp_path / "report-pair"
    crafted.mkdir()
    (crafted / RECORDING_NAME).write_bytes(fake_bytes)
    (crafted / DIGEST_NAME).write_bytes((digest + "\n").encode("ascii"))
    with pytest.raises(ValueError, match="recording, not a generated readout"):
        load_saved_room_recording(crafted, expected_sha256=digest)
    restored = tmp_path / "restored.json"
    with pytest.raises(ValueError, match="recording, not a generated readout"):
        restore_room_recording(crafted, restored, expected_sha256=digest)
    assert not restored.exists()


def test_new_destinations_are_required_and_source_archive_is_not_modified(tmp_path):
    archive, digest, raw = _archive(tmp_path)
    existing = tmp_path / "existing"
    existing.mkdir()
    occupied = tmp_path / "existing.json"
    occupied.write_bytes(b"keep")
    with pytest.raises(ValueError, match="already exist"):
        copy_room_recording(archive, existing, expected_sha256=digest)
    with pytest.raises(ValueError, match="already exist"):
        restore_room_recording(archive, occupied, expected_sha256=digest)
    with pytest.raises(ValueError, match="outside"):
        copy_room_recording(archive, archive / "nested", expected_sha256=digest)
    with pytest.raises(ValueError, match="outside"):
        restore_room_recording(archive, archive / "extra.json", expected_sha256=digest)
    with pytest.raises(ValueError, match="already exist"):
        save_room_recording(archive / RECORDING_NAME, archive, expected_sha256=digest)
    assert list(existing.iterdir()) == []
    assert occupied.read_bytes() == b"keep"
    assert {path.name for path in archive.iterdir()} == {RECORDING_NAME, DIGEST_NAME}
    assert (archive / RECORDING_NAME).read_bytes() == raw


@pytest.mark.parametrize("expected", ["wrong", "A" * 64, "0" * 64])
def test_save_refuses_malformed_or_wrong_expected_pin_without_publication(tmp_path, expected):
    source = tmp_path / "original.json"
    raw = _raw(_recording())
    source.write_bytes(raw)
    out = tmp_path / "archive"
    with pytest.raises(ValueError, match="digest"):
        save_room_recording(source, out, expected_sha256=expected)
    assert not out.exists() and source.read_bytes() == raw


def test_incomplete_copy_leaves_archive_readable_and_destination_retryable(tmp_path, monkeypatch):
    archive, digest, raw = _archive(tmp_path)
    out = tmp_path / "independent"
    write = Path.write_bytes

    def change_recording(path, data):
        return write(path, data + b"\n" if path.name == RECORDING_NAME else data)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "write_bytes", change_recording)
        with pytest.raises(OSError, match="staged artifact"):
            copy_room_recording(archive, out, expected_sha256=digest)
    assert not out.exists() and not list(tmp_path.glob(".runtime-artifacts-*"))
    assert load_saved_room_recording(archive, expected_sha256=digest).source_sha256 == digest
    copy_room_recording(archive, out, expected_sha256=digest)
    assert (out / RECORDING_NAME).read_bytes() == raw
    assert compare_room_recordings(archive, out, left_sha256=digest, right_sha256=digest)["same_exact_bytes"]


def test_synchronous_publication_failure_never_creates_partial_new_archive(tmp_path, monkeypatch):
    original = tmp_path / "original.json"
    raw = _raw(_recording())
    original.write_bytes(raw)
    out = tmp_path / "saved"
    actual_replace = artifact_publication.os.replace

    def reject_final_publish(source, target):
        if Path(target) == out:
            raise OSError("simulated local publication failure")
        return actual_replace(source, target)

    monkeypatch.setattr(artifact_publication.os, "replace", reject_final_publish)
    with pytest.raises(OSError, match="publication failure"):
        save_room_recording(original, out, expected_sha256=_digest(raw))
    assert not out.exists()
    assert original.read_bytes() == raw
    assert set(tmp_path.iterdir()) == {original}
