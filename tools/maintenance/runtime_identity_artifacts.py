"""Publish and check the maintained detached v1 identity artifact pair locally.

This operator explicitly selects source bytes, kind and expected raw hashes.
It does not discover runtime objects, import execution state, or grant validity.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from python.composition.byte_facts import matches_raw_bytes
from python.composition.declarations import ContentPin
from python.composition.identity import reject_duplicate_json_pairs
from python.runtime_contracts.runtime_identity_projection import (
    DIGEST_PROFILE,
    MAX_ARTIFACT_BYTES,
    SCHEMA_VERSION,
    RuntimeIdentityArtifactSelection,
    RuntimeIdentityProjectionError,
    VerifiedRuntimeIdentityArtifact,
    project_runtime_identity,
    read_verified_runtime_identity,
    require_runtime_identity_profile,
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


def _selection(kind: str, schema_version: str, digest_profile: str, digest: str) -> RuntimeIdentityArtifactSelection:
    _digest_bytes(digest)
    return RuntimeIdentityArtifactSelection(kind, schema_version, ContentPin(digest_profile, digest))


def _refuse_aliases(inputs: list[Path], output_dir: Path) -> None:
    for input_path in inputs:
        for name in (PAYLOAD_NAME, DIGEST_NAME):
            target = output_dir / name
            if input_path.resolve() == target.resolve() or (
                input_path.exists() and target.exists() and input_path.samefile(target)
            ):
                raise ValueError("identity artifact paths must not alias selected input files")


def _read_bounded(path: Path, limit: int) -> bytes:
    # Same bound as native artifact ingress; read the selected path once.
    with path.open("rb") as stream:
        return stream.read(limit + 1)


def publish_identity_artifact_bytes(
    output_dir: Path, payload: bytes, *, selection: RuntimeIdentityArtifactSelection,
) -> VerifiedRuntimeIdentityArtifact:
    """Actual owner publication from independent selection and immutable exact bytes.

    Never use a caller-created verified holder as an authority. Verify the
    supplied bytes with the existing v1 owner, then publish those exact bytes.
    The existing staged publisher owns local file installation/recovery.
    """
    verified = read_verified_runtime_identity(payload, selection=selection)
    publish_products(output_dir, {
        PAYLOAD_NAME: verified.data,
        DIGEST_NAME: _digest_bytes(selection.pin.digest),
    })
    return verified


def read_identity_artifact_files(
    artifact_dir: Path, *, selection: RuntimeIdentityArtifactSelection,
) -> VerifiedRuntimeIdentityArtifact:
    """Consume one already selected detached pair, preserving the verified bytes."""
    if not isinstance(selection, RuntimeIdentityArtifactSelection):
        raise RuntimeIdentityProjectionError("expected identity artifact selection")
    selection.validate()
    expected_digest = _digest_bytes(selection.pin.digest)
    if _read_bounded(artifact_dir / DIGEST_NAME, len(expected_digest)) != expected_digest:
        raise RuntimeIdentityProjectionError("identity detached digest does not match expected digest")
    payload = _read_bounded(artifact_dir / PAYLOAD_NAME, MAX_ARTIFACT_BYTES)
    return read_verified_runtime_identity(payload, selection=selection)


def produce_identity_artifacts(
    source_path: Path,
    output_dir: Path,
    *,
    kind: str,
    expected_source_sha256: str,
    projected_payload_path: Path | None = None,
    schema_version: str = SCHEMA_VERSION,
    digest_profile: str = DIGEST_PROFILE,
) -> str:
    """Publish from a pinned input; optionally consume an independently produced payload.

    The source's expected hash and selected kind establish the expected value
    and canonical payload. A supplied native projection must match that value
    and exact canonical bytes before the existing staged publisher is called.
    """
    require_runtime_identity_profile(schema_version, digest_profile)
    _digest_bytes(expected_source_sha256)
    # Do not use either independently selected input as a destination.
    inputs = [source_path]
    if projected_payload_path is not None:
        inputs.append(projected_payload_path)
    _refuse_aliases(inputs, output_dir)
    raw = source_path.read_bytes()
    if not matches_raw_bytes(raw, sha256=expected_source_sha256):
        raise RuntimeIdentityProjectionError("identity source does not match expected bytes")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicate_json_pairs)
    except (ValueError, RecursionError) as exc:
        raise RuntimeIdentityProjectionError("identity source is not valid UTF-8/JSON") from exc
    payload, digest = project_runtime_identity(
        kind, value, schema_version=schema_version, digest_profile=digest_profile,
    )
    if projected_payload_path is not None:
        # Consume exactly the verified candidate bytes, not a later path read.
        candidate = _read_bounded(projected_payload_path, MAX_ARTIFACT_BYTES)
        if candidate != payload:
            raise RuntimeIdentityProjectionError(
                "projected identity payload does not match pinned source and selected kind"
            )
        payload = candidate
    # Reuse the existing bounded local staged publisher; no concurrent-writer
    # or crash-consistent transaction guarantee is introduced.
    publish_identity_artifact_bytes(
        output_dir, payload, selection=_selection(kind, schema_version, digest_profile, digest),
    )
    return digest


def check_identity_artifacts(
    artifact_dir: Path, *, expected_kind: str, expected_sha256: str,
    schema_version: str = SCHEMA_VERSION, digest_profile: str = DIGEST_PROFILE,
) -> dict:
    """Compatibility value reader for the selected detached v1 artifact pair."""
    return read_identity_artifact_files(
        artifact_dir,
        selection=_selection(expected_kind, schema_version, digest_profile, expected_sha256),
    ).value_copy()


def republish_identity_artifacts(
    artifact_dir: Path, output_dir: Path, *, selection: RuntimeIdentityArtifactSelection,
    verified_payload_path: Path | None = None,
) -> VerifiedRuntimeIdentityArtifact:
    """Republish one selected pair unchanged, optionally consuming independent reader output.

    Source pair bytes and any independently verified payload are read once. An
    external reader's result must be identical to the separately selected and
    verified input pair, not just equivalent fields or a claimed digest.
    """
    inputs = [artifact_dir / PAYLOAD_NAME, artifact_dir / DIGEST_NAME]
    if verified_payload_path is not None:
        inputs.append(verified_payload_path)
    _refuse_aliases(inputs, output_dir)
    artifact = read_identity_artifact_files(artifact_dir, selection=selection)
    payload = artifact.data
    if verified_payload_path is not None:
        candidate = _read_bounded(verified_payload_path, MAX_ARTIFACT_BYTES)
        if candidate != payload:
            raise RuntimeIdentityProjectionError(
                "independent reader payload does not match selected artifact bytes"
            )
        payload = candidate
    return publish_identity_artifact_bytes(output_dir, payload, selection=selection)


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
    republish = commands.add_parser("republish", help="publish a selected detached artifact pair unchanged")
    republish.add_argument("--artifact-dir", type=Path, required=True)
    republish.add_argument("--kind", required=True)
    republish.add_argument("--sha256", required=True)
    republish.add_argument("--out", type=Path, required=True)
    republish.add_argument("--verified-payload", type=Path,
                           help="independent native reader output; exact selected artifact bytes")
    for command in (produce, check, republish):
        command.add_argument("--schema-version", default=SCHEMA_VERSION)
        command.add_argument("--digest-profile", default=DIGEST_PROFILE)
    args = parser.parse_args(argv)
    try:
        if args.command == "produce":
            digest = produce_identity_artifacts(
                args.source, args.out, kind=args.kind, expected_source_sha256=args.source_sha256,
                projected_payload_path=args.projected_payload, schema_version=args.schema_version,
                digest_profile=args.digest_profile,
            )
            print(json.dumps({
                "status": "produced", "kind": args.kind, "source_sha256": args.source_sha256,
                "sha256": digest,
            }))
        elif args.command == "check":
            check_identity_artifacts(
                args.artifact_dir, expected_kind=args.kind, expected_sha256=args.sha256,
                schema_version=args.schema_version, digest_profile=args.digest_profile,
            )
            print(json.dumps({"status": "verified", "kind": args.kind, "sha256": args.sha256}))
        else:
            selection = _selection(args.kind, args.schema_version, args.digest_profile, args.sha256)
            republish_identity_artifacts(
                args.artifact_dir, args.out, selection=selection,
                verified_payload_path=args.verified_payload,
            )
            print(json.dumps({
                "status": "republished", "kind": selection.kind,
                "schema_version": selection.schema_version,
                "digest_profile": selection.pin.profile, "sha256": selection.pin.digest,
            }))
    except (OSError, ValueError, TypeError) as exc:
        print(f"identity artifact {args.command} failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
