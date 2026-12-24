"""Read a pinned detached EF Runtime identity artifact without starting a host.

Supply the expected kind, version, digest profile and raw-byte SHA-256
independently of the artifact files. Stdout is only the exact verified payload
(bytes, not a regenerated JSON document). Verification grants no live Runtime
reference, authority, authenticity or freshness.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from python.composition.declarations import ContentPin
from python.runtime_contracts.runtime_identity_artifact_files import read_identity_artifact_files
from python.runtime_contracts.runtime_identity_projection import (
    RuntimeIdentityArtifactSelection,
    negotiate_runtime_identity_read_contract,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-dir", type=Path, required=True)
    parser.add_argument("--kind", required=True)
    parser.add_argument("--schema-version", required=True)
    parser.add_argument("--digest-profile", required=True)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args(argv)

    try:
        # Check the independently requested capability before opening either
        # artifact file. Use the selected profile, without automatic fallback.
        contract = negotiate_runtime_identity_read_contract(
            kind=args.kind, schema_version=args.schema_version, digest_profile=args.digest_profile,
        )
        artifact = read_identity_artifact_files(
            args.artifact_dir,
            selection=RuntimeIdentityArtifactSelection(
                args.kind, contract.schema_version, ContentPin(contract.digest_profile, args.sha256),
            ),
        )
        sys.stdout.buffer.write(artifact.data)
    except (OSError, ValueError, TypeError) as exc:
        print(f"detached identity artifact read failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
