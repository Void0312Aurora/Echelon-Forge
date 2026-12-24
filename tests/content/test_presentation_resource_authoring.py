"""Executable owner authoring -> existing consumer handoff for ordinary visual bytes."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from echelon_forge_sdk.composition.declarations import DeclarationKey
from python.content.presentation_resource import (
    create_presentation_resource,
    encode_presentation_resource,
    parse_presentation_resource,
    verify_presentation_resource,
)

_KEY = DeclarationKey("room.material", "colour-card", "1")
_ASSET = b'<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"><rect width="8" height="8" fill="#ccddee"/></svg>'
_VALUES = {
    "key": _KEY,
    "owner_ref": "room.art",
    "media_type": "image/svg+xml",
    "format_version": "1.1",
    "source_ref": "palette-source",
    "license": "CC0-1.0",
}
_SELECTION = {
    "expected_key": _KEY,
    "expected_owner_ref": "room.art",
    "expected_media_type": "image/svg+xml",
    "expected_format_version": "1.1",
}
_ARGUMENTS = [
    "--namespace", "room.material", "--local-id", "colour-card", "--version", "1",
    "--owner-ref", "room.art", "--media-type", "image/svg+xml", "--format-version", "1.1",
]


def test_authoring_builds_existing_descriptor_from_exact_bytes():
    descriptor = create_presentation_resource(_ASSET, **_VALUES)
    encoded = encode_presentation_resource(descriptor)
    assert encoded == encode_presentation_resource(descriptor)
    document = json.loads(encoded)
    assert document["schema_version"] == "ef.presentation-resource.v1"
    assert document["content"] == {
        "profile": "raw-file-sha256.v1",
        "digest": hashlib.sha256(_ASSET).hexdigest(),
        "size_bytes": len(_ASSET),
    }
    admitted = parse_presentation_resource(encoded)
    assert admitted == descriptor
    assert verify_presentation_resource(admitted, _ASSET, **_SELECTION).data is _ASSET


def test_encoding_retains_all_existing_valid_size_and_text_values():
    descriptor = create_presentation_resource(_ASSET, **{
        **_VALUES, "source_ref": "palette.cafe\u0301"
    })
    document = json.loads(encode_presentation_resource(descriptor))
    document["content"]["size_bytes"] = 2**54
    parsed = parse_presentation_resource(json.dumps(document))
    encoded = encode_presentation_resource(parsed)
    assert parse_presentation_resource(encoded) == parsed
    assert json.loads(encoded)["provenance"]["source_ref"] == "palette.cafe\u0301"


@pytest.mark.parametrize("data", [b"", bytearray(_ASSET), memoryview(_ASSET), "svg"])
def test_authoring_rejects_empty_or_nonimmutable_body(data):
    with pytest.raises(ValueError, match="nonempty immutable"):
        create_presentation_resource(data, **_VALUES)


@pytest.mark.parametrize(("field", "invalid"), [
    ("key", "not-a-declaration"), ("owner_ref", None), ("format_version", ""),
    ("media_type", " image/svg+xml"), ("source_ref", "x\x00y"), ("license", ""),
])
def test_authoring_reuses_existing_metadata_validation(field, invalid):
    with pytest.raises(ValueError):
        create_presentation_resource(_ASSET, **{**_VALUES, field: invalid})


def _invoke(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-B", "-m", "python.content.presentation_resource", *args],
        cwd=Path(__file__).resolve().parents[2], capture_output=True, timeout=20, check=False,
    )


def test_cli_producer_and_separate_existing_reader_on_real_local_files(tmp_path):
    body = tmp_path / "colour-card.svg"
    manifest = tmp_path / "descriptor.json"
    source = tmp_path / "passive-absent-source"
    body.write_bytes(_ASSET)
    args = ["describe", "--asset", str(body), *_ARGUMENTS,
            "--source-ref", str(source), "--license", "CC0-1.0"]
    produced = _invoke(*args)
    assert produced.returncode == 0, produced.stderr
    assert _invoke(*args).stdout == produced.stdout
    manifest.write_bytes(produced.stdout)
    assert not source.exists()

    consumer_args = ["verify", "--asset", str(body), "--manifest", str(manifest), *_ARGUMENTS]
    consumed = _invoke(*consumer_args)
    assert consumed.returncode == 0, consumed.stderr
    assert json.loads(consumed.stdout)["status"] == "verified"
    body.write_bytes(_ASSET.replace(b"#ccddee", b"#aabbcc"))
    changed = _invoke(*consumer_args)
    assert changed.returncode != 0
    assert b"identity or size mismatch" in changed.stderr


def test_cli_description_failure_has_no_partial_descriptor(tmp_path):
    body = tmp_path / "empty.svg"
    body.write_bytes(b"")
    result = _invoke("describe", "--asset", str(body), *_ARGUMENTS,
                     "--source-ref", "palette", "--license", "CC0-1.0")
    assert result.returncode != 0
    assert not result.stdout
    assert b"description failed" in result.stderr
