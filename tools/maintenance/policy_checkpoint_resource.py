"""Read-only maintenance inspection of an explicitly selected opaque resource."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from python.composition.declarations import ContentPin
from python.tasking_contracts.policy_checkpoint_resource import (
    RAW_FILE_PROFILE,
    read_pinned_checkpoint_descriptor,
    verify_checkpoint_resource,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--descriptor", type=Path, required=True)
    parser.add_argument("--descriptor-sha256", required=True)
    parser.add_argument("--expected-metadata", type=Path, required=True)
    parser.add_argument("--expected-metadata-sha256", required=True)
    parser.add_argument("--artifact", type=Path, required=True)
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
    except (OSError, ValueError) as exc:
        print(f"Static checkpoint resource verification failed: {exc}", file=sys.stderr)
        return 1
    declaration = resource.declaration
    pin = declaration.content_pin
    assert pin is not None
    print(json.dumps({
        "status": "verified_static_bytes",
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
