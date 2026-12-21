"""Owner-issued metadata and exact-byte verification for a selected static visual asset.

This is not a resource locator, model parser, signature, rights assessment, or
runtime importer. The consumer supplies independent expected identity and
compatibility, and explicitly selects the local bytes to verify.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from python.composition.byte_facts import matches_raw_bytes
from python.composition.declarations import ContentPin, Declaration, DeclarationKey

_SCHEMA_VERSION = "ef.presentation-resource.v1"
_KIND = "presentation.visual_asset"
_PROFILE = "raw-file-sha256.v1"
_DIGEST = re.compile(r"[0-9a-f]{64}")

__all__ = [
    "PresentationResource",
    "VerifiedPresentationResource",
    "parse_presentation_resource",
    "verify_presentation_resource",
]


def _require_text(value: object, name: str) -> None:
    if not isinstance(value, str) or not value or value.strip() != value or "\0" in value:
        raise ValueError(f"{name} must be nonempty text without surrounding whitespace or NUL")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError(f"{name} must be valid UTF-8 text") from exc


@dataclass(frozen=True)
class PresentationResource:
    """Validated metadata; compatibility and provenance are declared, not established."""

    declaration: Declaration
    size_bytes: int
    media_type: str
    format_version: str
    source_ref: str
    license: str

    def __post_init__(self) -> None:
        declaration = self.declaration
        if (
            not isinstance(declaration, Declaration)
            or declaration.kind != _KIND
            or declaration.payload_index != 0
        ):
            raise ValueError("expected presentation.visual_asset declaration with payload_index=0")

        key = declaration.key
        for value, name in (
            (key.namespace, "key.namespace"),
            (key.local_id, "key.local_id"),
            (key.exact_version, "key.exact_version"),
            (declaration.owner_ref, "owner_ref"),
            (self.media_type, "compatibility.media_type"),
            (self.format_version, "compatibility.format_version"),
            (self.source_ref, "provenance.source_ref"),
            (self.license, "provenance.license"),
        ):
            _require_text(value, name)

        pin = declaration.content_pin
        if pin is None or pin.profile != _PROFILE:
            raise ValueError(f"content.profile must be {_PROFILE}")
        if not _DIGEST.fullmatch(pin.digest):
            raise ValueError("content.digest must be 64 lowercase hexadecimal characters")
        if type(self.size_bytes) is not int or self.size_bytes <= 0:
            raise ValueError("content.size_bytes must be a positive integer")


@dataclass(frozen=True)
class VerifiedPresentationResource:
    """Verification result retaining the original immutable bytes for the caller."""

    resource: PresentationResource
    data: bytes = field(repr=False)


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(f"duplicate JSON field: {name!r}")
        result[name] = value
    return result


def _invalid_constant(token: str) -> None:
    raise ValueError(f"invalid JSON constant: {token}")


def _required_object(value: object, names: tuple[str, ...], at: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{at} must be an object")
    expected = set(names)
    actual = set(value)
    if expected != actual:
        raise ValueError(
            f"{at} fields mismatch: missing={sorted(expected - actual)}, "
            f"unexpected={sorted(actual - expected)}"
        )
    return value


def parse_presentation_resource(document: str | bytes) -> PresentationResource:
    """Parse one strict UTF-8 v1 descriptor without opening referenced content."""
    try:
        if isinstance(document, bytes):
            document = document.decode("utf-8")
        elif isinstance(document, str):
            # Refuse raw surrogate code points in text inputs, as in byte inputs.
            document.encode("utf-8")
        else:
            raise ValueError("presentation resource document must be str or bytes")
        raw = json.loads(
            document, object_pairs_hook=_unique_object, parse_constant=_invalid_constant
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("invalid UTF-8 presentation resource JSON document") from exc

    root = _required_object(
        raw,
        ("schema_version", "key", "owner_ref", "content", "compatibility", "provenance"),
        "descriptor",
    )
    if root["schema_version"] != _SCHEMA_VERSION:
        raise ValueError(f"schema_version must be {_SCHEMA_VERSION}")

    key = _required_object(root["key"], ("namespace", "local_id", "exact_version"), "key")
    content = _required_object(root["content"], ("profile", "digest", "size_bytes"), "content")
    compatibility = _required_object(
        root["compatibility"], ("media_type", "format_version"), "compatibility"
    )
    provenance = _required_object(root["provenance"], ("source_ref", "license"), "provenance")

    # The Kernel types own generic metadata structure. Translate their type
    # failures at this external descriptor ingress; v1-specific invariants
    # live on PresentationResource, not in the generic Kernel types.
    try:
        declaration = Declaration(
            key=DeclarationKey(key["namespace"], key["local_id"], key["exact_version"]),
            kind=_KIND,
            owner_ref=root["owner_ref"],
            payload_index=0,
            content_pin=ContentPin(content["profile"], content["digest"]),
        )
    except TypeError as exc:
        raise ValueError(f"invalid presentation resource declaration: {exc}") from exc

    return PresentationResource(
        declaration=declaration,
        size_bytes=content["size_bytes"],
        media_type=compatibility["media_type"],
        format_version=compatibility["format_version"],
        source_ref=provenance["source_ref"],
        license=provenance["license"],
    )


def verify_presentation_resource(
    resource: PresentationResource,
    data: bytes,
    *,
    expected_key: DeclarationKey,
    expected_owner_ref: str,
    expected_media_type: str,
    expected_format_version: str,
) -> VerifiedPresentationResource:
    """Verify independent exact selection and whole-file raw-byte identity.

    Verification makes no claim about the interpretation or rendering of the bytes.
    """
    if not isinstance(resource, PresentationResource):
        raise ValueError("resource must be validated PresentationResource metadata")
    if type(data) is not bytes:
        raise ValueError("resource data must be immutable bytes")
    if not isinstance(expected_key, DeclarationKey):
        raise ValueError("expected_key must be a DeclarationKey")
    for value, name in (
        (expected_owner_ref, "expected_owner_ref"),
        (expected_media_type, "expected_media_type"),
        (expected_format_version, "expected_format_version"),
    ):
        _require_text(value, name)

    declaration = resource.declaration
    if declaration.key != expected_key:
        raise ValueError("resource key mismatch")
    if declaration.owner_ref != expected_owner_ref:
        raise ValueError("resource owner_ref mismatch")
    if resource.media_type != expected_media_type:
        raise ValueError("resource media_type mismatch")
    if resource.format_version != expected_format_version:
        raise ValueError("resource format_version mismatch")

    pin = declaration.content_pin
    assert pin is not None  # PresentationResource's invariant
    if not matches_raw_bytes(data, sha256=pin.digest, size=resource.size_bytes):
        raise ValueError("resource byte identity or size mismatch")
    return VerifiedPresentationResource(resource=resource, data=data)


def _descriptor_fields(resource: PresentationResource) -> dict:
    declaration = resource.declaration
    key = declaration.key
    pin = declaration.content_pin
    assert pin is not None  # PresentationResource's invariant
    return {
        "schema_version": _SCHEMA_VERSION,
        "key": {
            "namespace": key.namespace,
            "local_id": key.local_id,
            "exact_version": key.exact_version,
        },
        "owner_ref": declaration.owner_ref,
        "content": {
            "profile": pin.profile,
            "digest": pin.digest,
            "size_bytes": resource.size_bytes,
        },
        "compatibility": {
            "media_type": resource.media_type,
            "format_version": resource.format_version,
        },
        "provenance": {"source_ref": resource.source_ref, "license": resource.license},
    }


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    verify = commands.add_parser("verify", help="verify explicitly selected manifest and asset")
    verify.add_argument("--manifest", type=Path, required=True)
    verify.add_argument("--asset", type=Path, required=True)
    verify.add_argument("--namespace", required=True)
    verify.add_argument("--local-id", required=True)
    verify.add_argument("--version", required=True)
    verify.add_argument("--owner-ref", required=True)
    verify.add_argument("--media-type", required=True)
    verify.add_argument("--format-version", required=True)
    args = parser.parse_args(argv)

    try:
        # These explicit caller-supplied local paths are the only file reads.
        # The API hashes the very same immutable bytes; no separate path-based
        # hash or later fetch is needed.
        resource = parse_presentation_resource(args.manifest.read_bytes())
        verified = verify_presentation_resource(
            resource,
            args.asset.read_bytes(),
            expected_key=DeclarationKey(args.namespace, args.local_id, args.version),
            expected_owner_ref=args.owner_ref,
            expected_media_type=args.media_type,
            expected_format_version=args.format_version,
        )
    except (OSError, ValueError) as exc:
        print(f"presentation resource verification failed: {exc}", file=sys.stderr)
        return 1

    print(json.dumps({"status": "verified", **_descriptor_fields(verified.resource)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
