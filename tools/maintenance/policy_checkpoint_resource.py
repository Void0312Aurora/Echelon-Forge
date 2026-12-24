"""Inspect and optionally copy an explicitly selected static opaque resource."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from echelon_forge_sdk.composition.declarations import ContentPin
from python.tasking_contracts.policy_checkpoint_resource import (
    RAW_FILE_PROFILE,
    VerifiedCheckpointResource,
    read_pinned_checkpoint_descriptor,
    verify_checkpoint_resource,
)
from tools.maintenance.artifact_publication import publish_products


_DESCRIPTOR_NAME = "descriptor.json"
_RESOURCE_NAME = "resource.bin"


def _publish_verified_resource(
    out: Path, resource: VerifiedCheckpointResource, *, inputs: tuple[Path, ...]
) -> None:
    if out.exists() or out.is_symlink():
        raise ValueError("static resource output must be a new directory")
    try:
        resolved_out = out.resolve()
        resolved_inputs = {path.resolve() for path in inputs}
    except RuntimeError as exc:
        raise ValueError("static resource paths cannot be resolved") from exc
    if any(path == resolved_out or resolved_out in path.parents for path in resolved_inputs):
        raise ValueError("static resource output and inputs must not overlap")
    products = {
        _DESCRIPTOR_NAME: resource.descriptor_bytes,
        _RESOURCE_NAME: resource.data,
    }
    if any(resolved_out / name in resolved_inputs for name in products):
        raise ValueError("static resource output and inputs must not overlap")
    publish_products(out, products)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--descriptor", type=Path, required=True)
    parser.add_argument("--descriptor-sha256", required=True)
    parser.add_argument("--expected-metadata", type=Path, required=True)
    parser.add_argument("--expected-metadata-sha256", required=True)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--verified-out", type=Path, help="Copy verified bytes to a new directory")
    args = parser.parse_args(argv)
    try:
        expected = read_pinned_checkpoint_descriptor(
            args.expected_metadata.read_bytes(),
            expected_pin=ContentPin(RAW_FILE_PROFILE, args.expected_metadata_sha256),
        )
        resource = verify_checkpoint_resource(
            args.descriptor.read_bytes(),
            args.artifact.read_bytes(),
            expected_descriptor_pin=ContentPin(RAW_FILE_PROFILE, args.descriptor_sha256),
            expected_metadata=expected,
        )
        if args.verified_out is not None:
            _publish_verified_resource(
                args.verified_out, resource,
                inputs=(args.descriptor, args.expected_metadata, args.artifact),
            )
    except (OSError, ValueError) as exc:
        print(f"Static checkpoint resource verification failed: {exc}", file=sys.stderr)
        return 1
    declaration = resource.declaration
    pin = declaration.content_pin
    assert pin is not None
    print(json.dumps({
        "status": (
            "verified_static_bytes" if args.verified_out is None else "published_verified_static_bytes"
        ),
        "key": {
            "namespace": declaration.key.namespace,
            "local_id": declaration.key.local_id,
            "exact_version": declaration.key.exact_version,
        },
        "kind": declaration.kind,
        "owner_ref": declaration.owner_ref,
        "descriptor_sha256": resource.descriptor_pin.digest,
        "expected_metadata_sha256": args.expected_metadata_sha256,
        "artifact": {
            "profile": pin.profile,
            "sha256": pin.digest,
            "size_bytes": len(resource.data),
        },
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
