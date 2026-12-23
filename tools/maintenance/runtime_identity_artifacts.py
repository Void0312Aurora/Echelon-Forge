"""Publish and check the proposed passive identity artifact pair locally.

This operator explicitly selects source bytes, kind and expected raw hashes.
It does not discover runtime objects, import execution state, or grant validity.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from python.composition.byte_facts import matches_raw_bytes
from python.composition.identity import reject_duplicate_json_pairs
from python.runtime_contracts.runtime_identity_projection import (
    RuntimeIdentityProjectionError,
    project_runtime_identity,
    read_runtime_identity,
)
from tools.maintenance.artifact_publication import publish_products


PAYLOAD_NAME = "identity.json"
DIGEST_NAME = "identity.sha256"


def _digest_bytes(digest: str) -> bytes:
    """Use one exact spelling for the detached manifest."""
    if (
        type(digest) is not str
        or len(digest) != 64
        or any(char not in "0123456789abcdef" for char in digest)
    ):
        raise RuntimeIdentityProjectionError("expected a lowercase SHA-256 digest")
    return (digest + "\n").encode("ascii")


def produce_identity_artifacts(
    source_path: Path,
    output_dir: Path,
    *,
    kind: str,
    expected_source_sha256: str,
    projected_payload_path: Path | None = None,
) -> str:
    """Publish from a pinned input; optionally consume an independently produced payload.

    The source's expected hash and selected kind establish the expected value
    and canonical payload. A supplied native projection must match that value
    and exact canonical bytes before the existing staged publisher is called.
    """
    _digest_bytes(expected_source_sha256)
    # Do not use either independently selected input as a destination.
    inputs = [source_path]
    if projected_payload_path is not None:
        inputs.append(projected_payload_path)
    for input_path in inputs:
        for name in (PAYLOAD_NAME, DIGEST_NAME):
            target = output_dir / name
            if input_path.resolve() == target.resolve() or (
                input_path.exists() and target.exists() and input_path.samefile(target)
            ):
                raise ValueError("identity artifact paths must not alias the source or projected payload")
    raw = source_path.read_bytes()
    if not matches_raw_bytes(raw, sha256=expected_source_sha256):
        raise RuntimeIdentityProjectionError("identity source does not match expected bytes")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicate_json_pairs)
    except (ValueError, RecursionError) as exc:
        raise RuntimeIdentityProjectionError("identity source is not valid UTF-8/JSON") from exc
    payload, digest = project_runtime_identity(kind, value)
    if projected_payload_path is not None:
        # Consume exactly the verified candidate bytes, not a later path read.
        candidate = projected_payload_path.read_bytes()
        if candidate != payload:
            raise RuntimeIdentityProjectionError(
                "projected identity payload does not match pinned source and selected kind"
            )
        payload = candidate
    # Reuse the existing bounded local staged publisher; no concurrent-writer
    # or crash-consistent transaction guarantee is introduced.
    publish_products(output_dir, {PAYLOAD_NAME: payload, DIGEST_NAME: _digest_bytes(digest)})
    return digest


def check_identity_artifacts(
    artifact_dir: Path, *, expected_kind: str, expected_sha256: str
) -> dict[str, Any]:
    """Verify a separately selected kind and digest against both stored files."""
    expected_digest = _digest_bytes(expected_sha256)
    if (artifact_dir / DIGEST_NAME).read_bytes() != expected_digest:
        raise RuntimeIdentityProjectionError("identity detached digest does not match expected digest")
    return read_runtime_identity(
        (artifact_dir / PAYLOAD_NAME).read_bytes(),
        expected_kind=expected_kind,
        expected_sha256=expected_sha256,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    produce = commands.add_parser("produce", help="publish a canonical pair from pinned source JSON")
    produce.add_argument("--source", type=Path, required=True)
    produce.add_argument("--source-sha256", required=True)
    produce.add_argument("--kind", required=True)
    produce.add_argument("--out", type=Path, required=True)
    produce.add_argument(
        "--projected-payload", type=Path,
        help="publish externally projected bytes only if they match the pinned input exactly",
    )
    check = commands.add_parser("check", help="check canonical files against independent expectations")
    check.add_argument("--artifact-dir", type=Path, required=True)
    check.add_argument("--kind", required=True)
    check.add_argument("--sha256", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "produce":
            digest = produce_identity_artifacts(
                args.source, args.out, kind=args.kind, expected_source_sha256=args.source_sha256,
                projected_payload_path=args.projected_payload,
            )
            print(json.dumps({
                "status": "produced", "kind": args.kind, "source_sha256": args.source_sha256,
                "sha256": digest,
            }))
        else:
            check_identity_artifacts(
                args.artifact_dir, expected_kind=args.kind, expected_sha256=args.sha256
            )
            print(json.dumps({"status": "verified", "kind": args.kind, "sha256": args.sha256}))
    except (OSError, ValueError, TypeError) as exc:
        print(f"identity artifact {args.command} failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
