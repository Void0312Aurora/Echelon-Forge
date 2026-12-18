"""Source-test evidence only; no generator, CLI, or production admission path."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from python.composition.byte_facts import raw_file_facts, raw_sha256
from python.scenario.resource_paths import (
    UnsafeResourcePath,
    confine_resolved_resource_path,
    portable_resource_path,
)


_HEX64 = re.compile(r"^[0-9a-f]{64}$")
# Historical evidence, not a build lock or a dependency to fetch.
_HISTORICAL_PATCH_SHA256 = (
    "26536836d46aa7bc3e03da3449b4c52391f096527ab58f365d5dd4b96b9052ee"
)
_FROZEN_ENVELOPE_MEMBERS = {
    "bundle.json",
    "provenance.json",
    "rasters/elevation.f32le",
    "rasters/landcover.u8",
    "vectors/buildings.cmo.json",
    "vectors/hydrology.cmo.json",
    "vectors/roads.cmo.json",
}


class FrozenFixtureVerificationError(RuntimeError):
    pass


def verify_pinned_file(path: Path, sha256: str, byte_length: int) -> None:
    if raw_file_facts(path) != (sha256, byte_length):
        raise FrozenFixtureVerificationError("frozen source input checksum or byte length mismatch")


def _load_json(path: Path, *, raw: bytes | None = None) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8") if raw is None else raw.decode("utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FrozenFixtureVerificationError(f"failed to read {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise FrozenFixtureVerificationError(f"{path} must contain a JSON object")
    return value


def _safe_checksum_path(root: Path, relative_path: str) -> Path:
    try:
        pure = portable_resource_path(relative_path)
    except UnsafeResourcePath:
        raise FrozenFixtureVerificationError(f"unsafe checksum path: {relative_path!r}") from None
    resolved = root.joinpath(*pure.parts).resolve(strict=True)
    try:
        return confine_resolved_resource_path(root, resolved)
    except UnsafeResourcePath:
        raise FrozenFixtureVerificationError(f"checksum path escapes bundle: {relative_path!r}") from None


def _verify_checksum_manifest(
    bundle_root: Path, *, retain: str | None = None,
) -> tuple[dict[str, str], bytes | None]:
    """Stream digest-only members; retain exact bytes for a member the caller decodes."""
    checksum_path = bundle_root / "checksums.sha256"
    try:
        confined_checksum_path = _safe_checksum_path(bundle_root, checksum_path.name)
        lines = confined_checksum_path.read_text(encoding="utf-8").splitlines()
    except FrozenFixtureVerificationError:
        raise
    # Path.resolve raises RuntimeError for symbolic-link loops on Python 3.12.
    # The manifest read has historically translated such IO failures.
    except (OSError, RuntimeError) as exc:
        raise FrozenFixtureVerificationError(f"failed to read {checksum_path}: {exc}") from exc
    if not lines:
        raise FrozenFixtureVerificationError("checksums.sha256 is empty")
    verified: dict[str, str] = {}
    verified_paths: set[Path] = set()
    retained = None
    for line in lines:
        digest, separator, relative_path = line.partition("  ")
        if not separator or not _HEX64.fullmatch(digest) or not relative_path:
            raise FrozenFixtureVerificationError(f"invalid checksum line: {line!r}")
        path = _safe_checksum_path(bundle_root, relative_path)
        if relative_path == retain:
            retained = path.read_bytes()
            actual = raw_sha256(retained)
        else:
            actual, _ = raw_file_facts(path)
        if actual != digest:
            raise FrozenFixtureVerificationError(f"checksum mismatch: {relative_path}")
        if relative_path in verified or path in verified_paths:
            raise FrozenFixtureVerificationError(f"duplicate checksum path: {relative_path}")
        verified[relative_path] = digest
        verified_paths.add(path)
    return verified, retained


def verify_checksum_manifest(bundle_root: Path) -> dict[str, str]:
    checksums, _ = _verify_checksum_manifest(bundle_root)
    return checksums


def verify_retained_bundle(
    bundle_root: Path, result: Any, *, request_path: Path,
) -> dict[str, Any]:
    checksums, descriptor_bytes = _verify_checksum_manifest(bundle_root, retain="bundle.json")
    if set(checksums) != _FROZEN_ENVELOPE_MEMBERS or descriptor_bytes is None:
        raise FrozenFixtureVerificationError("retained checksum envelope membership mismatch")
    bundle = _load_json(bundle_root / "bundle.json", raw=descriptor_bytes)
    lineage = bundle.get("lineage")
    if not isinstance(lineage, dict) or lineage.get("contract") != "arnis_continuous_metric.v1":
        raise FrozenFixtureVerificationError("CMO bundle is missing required continuous metric lineage")
    generator = bundle.get("generator")
    if not isinstance(generator, dict):
        raise FrozenFixtureVerificationError("CMO bundle is missing generator identity")
    if generator.get("exporter_patch_id") != "0001-cmo-continuous-bundle-export-v1":
        raise FrozenFixtureVerificationError("CMO bundle was not produced by the continuous exporter patch")
    if generator.get("exporter_patch_sha256") != _HISTORICAL_PATCH_SHA256:
        raise FrozenFixtureVerificationError("CMO bundle exporter patch SHA-256 does not match the historical evidence pin")
    if not result.valid or result.manifest is None:
        message = result.errors[0] if result.errors else result.rejection_reason
        raise FrozenFixtureVerificationError(f"CMO bundle contract rejection: {message}")
    if result.bundle_digest_sha256 != checksums["bundle.json"]:
        raise FrozenFixtureVerificationError("bundle result digest differs from independently verified descriptor")
    counts = Counter(item.catalog_ref for item in result.manifest.objects)
    verification = {
        "bundle_digest_sha256": result.bundle_digest_sha256,
        "catalog_counts": dict(sorted(counts.items())),
        "checksum_file_count": len(checksums),
        "manifest_id": result.manifest.manifest_id,
        "object_count": len(result.manifest.objects),
        "valid": True,
    }
    _verify_retained_request_expectations(request_path, generator, verification)
    return verification


def _verify_retained_request_expectations(
    request_path: Path,
    actual_generator: dict[str, Any],
    verification: dict[str, Any],
) -> None:
    request = _load_json(request_path)
    expected_generator = request.get("generator")
    if isinstance(expected_generator, dict):
        for key in (
            "id",
            "version",
            "upstream_revision",
            "exporter_version",
            "exporter_patch_id",
            "exporter_patch_sha256",
        ):
            if key in expected_generator and actual_generator.get(key) != expected_generator[key]:
                raise FrozenFixtureVerificationError(f"retained bundle generator mismatch for {key}")
    expected = request.get("expected")
    if not isinstance(expected, dict):
        return
    expected_digest = expected.get("bundle_manifest_sha256")
    if expected_digest and verification["bundle_digest_sha256"] != expected_digest:
        raise FrozenFixtureVerificationError("retained bundle does not match the request's retained bundle SHA-256")
    expected_counts = expected.get("feature_counts")
    if isinstance(expected_counts, dict):
        catalog_counts = verification["catalog_counts"]
        actual_counts = {
            "buildings": catalog_counts.get("catalog:arnis_building", 0),
            "hydrology": catalog_counts.get("catalog:arnis_hydrology", 0),
            "roads": catalog_counts.get("catalog:arnis_road", 0),
        }
        if actual_counts != expected_counts:
            raise FrozenFixtureVerificationError(
                f"retained feature counts differ from retained expectations: {actual_counts}"
            )
