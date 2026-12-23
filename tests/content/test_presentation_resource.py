"""Contract tests for one explicitly selected static visual resource."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from python.composition.declarations import ContentPin, Declaration, DeclarationKey
from python.content.presentation_resource import (
    parse_presentation_resource,
    verify_presentation_resource,
    verify_selected_presentation_resource,
)

# Inert test bytes deliberately contain CRLF, LF, NUL and non-UTF-8.
# The contract verifies exact bytes; it does not parse the claimed media format.
_DATA = b"lamp-fixture\r\nstatic\x00\xff\n"
_KEY = DeclarationKey("reference_room.assets", "lamp", "1")
_OWNER = "reference_room.art"
_MEDIA = "model/gltf-binary"
_FORMAT = "2.0"
_SELECTION = {
    "expected_key": _KEY,
    "expected_owner_ref": _OWNER,
    "expected_media_type": _MEDIA,
    "expected_format_version": _FORMAT,
}
_GROUPS = ("key", "content", "compatibility", "provenance")
_FIELDS = {
    "": ("schema_version", "key", "owner_ref", "content", "compatibility", "provenance"),
    "key": ("namespace", "local_id", "exact_version"),
    "content": ("profile", "digest", "size_bytes"),
    "compatibility": ("media_type", "format_version"),
    "provenance": ("source_ref", "license"),
}
_FIELD_CASES = [(group, field) for group, fields in _FIELDS.items() for field in fields]


def _descriptor(data: bytes = _DATA) -> dict:
    return {
        "schema_version": "ef.presentation-resource.v1",
        "key": {
            "namespace": "reference_room.assets",
            "local_id": "lamp",
            "exact_version": "1",
        },
        "owner_ref": _OWNER,
        "content": {
            "profile": "raw-file-sha256.v1",
            "digest": hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data),
        },
        "compatibility": {
            "media_type": _MEDIA,
            "format_version": _FORMAT,
        },
        "provenance": {
            "source_ref": "editable-lamp-source",
            "license": "CC0-1.0",
        },
    }


def _group(document: dict, group: str) -> dict:
    return document[group] if group else document


def test_strict_selection_retains_the_identical_verified_immutable_body():
    descriptor = json.dumps(_descriptor()).encode("utf-8")
    selected = verify_selected_presentation_resource(
        descriptor, _DATA,
        expected_descriptor_pin=ContentPin("raw-file-sha256.v1", hashlib.sha256(descriptor).hexdigest()),
        **_SELECTION,
    )
    assert selected.data is _DATA
    assert selected.resource.declaration.key == _KEY


@pytest.mark.parametrize("change", ["coordinated", "spelling", "profile", "owner", "format", "missing"])
def test_strict_selection_rejects_metadata_reissue_and_wrong_independent_expectations(change):
    document = _descriptor()
    expected = json.dumps(document).encode("utf-8")
    descriptor, data = expected, _DATA
    selection = dict(_SELECTION)
    pin = ContentPin("raw-file-sha256.v1", hashlib.sha256(expected).hexdigest())
    if change == "coordinated":
        data += b"replacement"
        descriptor = json.dumps(_descriptor(data)).encode("utf-8")
    elif change == "spelling":
        descriptor += b" "
    elif change == "profile":
        pin = ContentPin("different-profile", pin.digest)
    elif change == "owner":
        selection["expected_owner_ref"] = "different.owner"
    elif change == "format":
        selection["expected_format_version"] = "3.0"
    else:
        del document["provenance"]
        descriptor = json.dumps(document).encode("utf-8")
    with pytest.raises(ValueError):
        verify_selected_presentation_resource(
            descriptor, data, expected_descriptor_pin=pin, **selection,
        )


@pytest.mark.parametrize("as_bytes", [False, True], ids=["text", "utf8-bytes"])
def test_parse_preserves_exact_typed_owner_metadata(as_bytes):
    document = _descriptor()
    encoded = json.dumps(document)
    resource = parse_presentation_resource(encoded.encode("utf-8") if as_bytes else encoded)

    assert resource.declaration == Declaration(
        key=_KEY,
        kind="presentation.visual_asset",
        owner_ref=_OWNER,
        payload_index=0,
        content_pin=ContentPin("raw-file-sha256.v1", document["content"]["digest"]),
    )
    assert resource.size_bytes == len(_DATA)
    assert resource.media_type == _MEDIA
    assert resource.format_version == _FORMAT
    assert resource.source_ref == document["provenance"]["source_ref"]
    assert resource.license == "CC0-1.0"


@pytest.mark.parametrize("group,field", _FIELD_CASES)
def test_required_field_cannot_be_omitted(group, field):
    document = _descriptor()
    del _group(document, group)[field]
    with pytest.raises(ValueError):
        parse_presentation_resource(json.dumps(document))


@pytest.mark.parametrize("group", ("", *_GROUPS), ids=["root", *_GROUPS])
def test_unknown_field_is_rejected_at_every_object_level(group):
    document = _descriptor()
    _group(document, group)["unexpected"] = "metadata"
    with pytest.raises(ValueError):
        parse_presentation_resource(json.dumps(document))


@pytest.mark.parametrize(
    "group,field",
    [
        ("", "owner_ref"),
        ("key", "namespace"),
        ("content", "digest"),
        ("compatibility", "media_type"),
        ("provenance", "license"),
    ],
)
def test_duplicate_json_field_is_rejected_at_every_object_level(group, field):
    document = _descriptor()
    token = json.dumps(field) + ": " + json.dumps(_group(document, group)[field])
    encoded = json.dumps(document)
    assert encoded.count(token) == 1
    # An identical duplicate is still a duplicate, not a permissible override.
    duplicate = encoded.replace(token, token + ", " + token, 1)
    with pytest.raises(ValueError):
        parse_presentation_resource(duplicate)


@pytest.mark.parametrize(
    "encoded",
    ["[]", "null", "true", '"lamp"', "{", b'{"key":"\xff"}'],
    ids=["array", "null", "bool", "string", "invalid-json", "invalid-utf8"],
)
def test_document_must_be_valid_utf8_json_object(encoded):
    with pytest.raises(ValueError):
        parse_presentation_resource(encoded)


@pytest.mark.parametrize("group", _GROUPS)
def test_nested_metadata_is_an_object_not_a_sequence(group):
    document = _descriptor()
    document[group] = []
    with pytest.raises(ValueError):
        parse_presentation_resource(json.dumps(document))


_STRING_CASES = [
    (group, field)
    for group, field in _FIELD_CASES
    if not (group == "" and field in _GROUPS)
    and (group, field) != ("content", "size_bytes")
]


@pytest.mark.parametrize("group,field", _STRING_CASES)
def test_text_fields_reject_non_strings(group, field):
    document = _descriptor()
    _group(document, group)[field] = 1
    with pytest.raises(ValueError):
        parse_presentation_resource(json.dumps(document))


@pytest.mark.parametrize("value", ["", " lamp", "lamp ", "lamp\x00name"])
def test_exact_text_must_be_nonempty_trimmed_and_without_nul(value):
    document = _descriptor()
    document["key"]["local_id"] = value
    with pytest.raises(ValueError):
        parse_presentation_resource(json.dumps(document))


@pytest.mark.parametrize(
    "group,field,value",
    [
        ("", "schema_version", "ef.presentation-resource.v2"),
        ("key", "exact_version", None),
        ("content", "profile", "semantic-json-sha256.v1"),
        ("content", "digest", "0" * 63),
        ("content", "digest", "0" * 65),
        ("content", "digest", "A" * 64),
        ("content", "digest", "g" * 64),
        ("content", "size_bytes", False),
        ("content", "size_bytes", True),
        ("content", "size_bytes", 0),
        ("content", "size_bytes", -1),
        ("content", "size_bytes", 1.0),
        ("content", "size_bytes", "1"),
    ],
)
def test_strict_schema_profile_digest_version_and_size(group, field, value):
    document = _descriptor()
    _group(document, group)[field] = value
    with pytest.raises(ValueError):
        parse_presentation_resource(json.dumps(document))


def test_unicode_text_is_not_normalized():
    document = _descriptor()
    document["key"]["namespace"] = "room.cafe\u0301"
    resource = parse_presentation_resource(json.dumps(document, ensure_ascii=False).encode("utf-8"))
    exact_key = DeclarationKey("room.cafe\u0301", "lamp", "1")
    assert resource.declaration.key == exact_key
    selection = {**_SELECTION, "expected_key": exact_key}
    assert verify_presentation_resource(resource, _DATA, **selection).data is _DATA
    with pytest.raises(ValueError):
        verify_presentation_resource(
            resource, _DATA, **{**selection, "expected_key": DeclarationKey("room.caf\u00e9", "lamp", "1")}
        )


def test_verification_retains_same_immutable_resource_and_raw_bytes(tmp_path):
    document = _descriptor()
    absent_source = tmp_path / "editable-source-not-needed"
    document["provenance"]["source_ref"] = str(absent_source)
    resource = parse_presentation_resource(json.dumps(document))
    assert not absent_source.exists()

    result = verify_presentation_resource(resource, _DATA, **_SELECTION)
    assert result.resource is resource
    assert result.data is _DATA
    assert resource.source_ref == str(absent_source)
    assert not absent_source.exists()
    with pytest.raises(AttributeError):
        resource.size_bytes = 1
    with pytest.raises(AttributeError):
        resource.declaration.owner_ref = "different-owner"
    with pytest.raises(AttributeError):
        result.data = b"different"


@pytest.mark.parametrize(
    "field,value",
    [
        ("expected_key", DeclarationKey("another_room.assets", "lamp", "1")),
        ("expected_key", DeclarationKey("reference_room.assets", "ceiling_lamp", "1")),
        ("expected_key", DeclarationKey("reference_room.assets", "lamp", "2")),
        ("expected_key", DeclarationKey("reference_room.assets", "lamp")),
        ("expected_owner_ref", "another_owner"),
        ("expected_media_type", "application/octet-stream"),
        ("expected_format_version", "3.0"),
    ],
)
def test_expected_selection_is_independent_of_document(field, value):
    resource = parse_presentation_resource(json.dumps(_descriptor()))
    with pytest.raises(ValueError):
        verify_presentation_resource(resource, _DATA, **{**_SELECTION, field: value})


def test_independently_hash_valid_peer_is_not_selected_resource():
    data = b"another inert lamp"
    document = _descriptor(data)
    document["key"]["local_id"] = "peer-lamp"
    peer = parse_presentation_resource(json.dumps(document))
    with pytest.raises(ValueError):
        verify_presentation_resource(peer, data, **_SELECTION)
    peer_selection = {**_SELECTION, "expected_key": DeclarationKey("reference_room.assets", "peer-lamp", "1")}
    assert verify_presentation_resource(peer, data, **peer_selection).data is data


@pytest.mark.parametrize(
    "data",
    [
        b"X" + _DATA[1:],  # same size, different content
        _DATA[:-1],       # length mismatch
        _DATA + b"\n",   # length mismatch
        _DATA.replace(b"\r\n", b"\n"),  # no newline normalization
    ],
)
def test_raw_bytes_must_match_content_pin(data):
    resource = parse_presentation_resource(json.dumps(_descriptor()))
    with pytest.raises(ValueError):
        verify_presentation_resource(resource, data, **_SELECTION)


def test_matching_digest_does_not_override_declared_size():
    document = _descriptor()
    document["content"]["size_bytes"] += 1
    resource = parse_presentation_resource(json.dumps(document))
    with pytest.raises(ValueError):
        verify_presentation_resource(resource, _DATA, **_SELECTION)


def test_verification_does_not_publish_mutable_body():
    resource = parse_presentation_resource(json.dumps(_descriptor()))
    with pytest.raises(ValueError):
        verify_presentation_resource(resource, bytearray(_DATA), **_SELECTION)


def _cli(manifest: Path, asset: Path, *, version: str = "1") -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "python.content.presentation_resource",
            "verify",
            "--manifest",
            str(manifest),
            "--asset",
            str(asset),
            "--namespace",
            "reference_room.assets",
            "--local-id",
            "lamp",
            "--version",
            version,
            "--owner-ref",
            _OWNER,
            "--media-type",
            _MEDIA,
            "--format-version",
            _FORMAT,
        ],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )


def test_cli_success_returns_deterministic_descriptor_json(tmp_path):
    manifest = tmp_path / "lamp.json"
    asset = tmp_path / "lamp.glb"
    document = _descriptor()
    document["provenance"]["source_ref"] = str(tmp_path / "unavailable-source")
    manifest.write_text(json.dumps(document), encoding="utf-8")
    asset.write_bytes(_DATA)
    first = _cli(manifest, asset)
    second = _cli(manifest, asset)
    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert json.loads(first.stdout) == {"status": "verified", **document}
    assert first.stdout == second.stdout


@pytest.mark.parametrize(
    "failure",
    ["wrong-expected-version", "changed-content", "wrong-key", "malformed", "missing-asset"],
)
def test_cli_failure_has_nonzero_exit_and_stderr(tmp_path, failure):
    manifest = tmp_path / "lamp.json"
    asset = tmp_path / "lamp.glb"
    document = _descriptor()
    if failure == "wrong-key":
        document["key"]["local_id"] = "peer-lamp"
    manifest.write_text("{" if failure == "malformed" else json.dumps(document), encoding="utf-8")
    if failure != "missing-asset":
        asset.write_bytes(b"X" + _DATA[1:] if failure == "changed-content" else _DATA)
    result = _cli(manifest, asset, version="2" if failure == "wrong-expected-version" else "1")
    assert result.returncode != 0
    assert result.stderr.strip()
    if result.stdout.strip():
        assert json.loads(result.stdout).get("status") != "verified"
