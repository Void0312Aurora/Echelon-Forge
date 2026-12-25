"""Content owner issuance and CLI for the maintained presentation resource v1.

The portable contract owns metadata shape and exact-byte verification; this
owner retains authoring and the existing public content API. No registration,
rights assessment, external lookup or rendering is performed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.composition.declarations import ContentPin, Declaration, DeclarationKey
from echelon_forge_sdk.contracts.presentation_resource import (
    PRESENTATION_RESOURCE_KIND,
    PRESENTATION_RESOURCE_PROFILE,
    PresentationResource,
    VerifiedPresentationResource,
    encode_presentation_resource,
    parse_presentation_resource,
    presentation_resource_document,
    verify_presentation_resource,
)

__all__ = [
    "PresentationResource",
    "VerifiedPresentationResource",
    "create_presentation_resource",
    "encode_presentation_resource",
    "parse_presentation_resource",
    "verify_presentation_resource",
]


def create_presentation_resource(
    data: bytes,
    *,
    key: DeclarationKey,
    owner_ref: str,
    media_type: str,
    format_version: str,
    source_ref: str,
    license: str,
) -> PresentationResource:
    """Issue metadata for the exact immutable bytes selected by the author.

    No source is opened or inferred. The owner supplies all declarations; this
    derives only the raw-byte content pin and size, not trust or compatibility.
    """
    if type(data) is not bytes or not data:
        raise ValueError("resource data must be nonempty immutable bytes")
    if not isinstance(key, DeclarationKey):
        raise ValueError("resource key must be a DeclarationKey")
    try:
        declaration = Declaration(
            key=key,
            kind=PRESENTATION_RESOURCE_KIND,
            owner_ref=owner_ref,
            payload_index=0,
            content_pin=ContentPin(PRESENTATION_RESOURCE_PROFILE, raw_sha256(data)),
        )
    except TypeError as exc:
        raise ValueError(f"invalid presentation resource declaration: {exc}") from exc
    return PresentationResource(
        declaration=declaration,
        size_bytes=len(data),
        media_type=media_type,
        format_version=format_version,
        source_ref=source_ref,
        license=license,
    )


def _selection_arguments(command: argparse.ArgumentParser) -> None:
    command.add_argument("--asset", type=Path, required=True)
    command.add_argument("--namespace", required=True)
    command.add_argument("--local-id", required=True)
    command.add_argument("--version", required=True)
    command.add_argument("--owner-ref", required=True)
    command.add_argument("--media-type", required=True)
    command.add_argument("--format-version", required=True)


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    verify = commands.add_parser("verify", help="verify explicitly selected manifest and asset")
    verify.add_argument("--manifest", type=Path, required=True)
    _selection_arguments(verify)
    describe = commands.add_parser("describe", help="produce a descriptor for exact selected bytes")
    _selection_arguments(describe)
    describe.add_argument("--source-ref", required=True)
    describe.add_argument("--license", required=True)
    args = parser.parse_args(argv)

    try:
        key = DeclarationKey(args.namespace, args.local_id, args.version)
        # Only explicitly selected paths are read. In both modes the exact
        # immutable asset snapshot is used once for the byte operation.
        if args.command == "describe":
            resource = create_presentation_resource(
                args.asset.read_bytes(),
                key=key,
                owner_ref=args.owner_ref,
                media_type=args.media_type,
                format_version=args.format_version,
                source_ref=args.source_ref,
                license=args.license,
            )
            # Do not open an output path selected by the resource metadata.
            # A caller may direct the deterministic descriptor to their file.
            sys.stdout.buffer.write(encode_presentation_resource(resource))
            return 0

        resource = parse_presentation_resource(args.manifest.read_bytes())
        verified = verify_presentation_resource(
            resource,
            args.asset.read_bytes(),
            expected_key=key,
            expected_owner_ref=args.owner_ref,
            expected_media_type=args.media_type,
            expected_format_version=args.format_version,
        )
    except (OSError, ValueError, TypeError) as exc:
        operation = "verification" if args.command == "verify" else "description"
        print(f"presentation resource {operation} failed: {exc}", file=sys.stderr)
        return 1

    print(json.dumps({"status": "verified", **presentation_resource_document(verified.resource)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
