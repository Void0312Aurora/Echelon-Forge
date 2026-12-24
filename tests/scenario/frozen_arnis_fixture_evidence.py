"""Source-test evidence only; no generator, CLI, or production admission path."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

from echelon_forge_sdk.composition.byte_facts import RawFileSnapshot, raw_file_facts, read_raw_file_snapshot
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
# Independent expected checksums.sha256 pins, retained from the source tests.
FROZEN_CHECKSUM_ENVELOPE_SHA256 = {
    "chicago_river_phase1": "df106db5af972ee7ede787248b3a41430132e46beb5a972dc2f1350695267643",
    "eastern_plain_infantry_phase1": "9c5291a4fa147063ef5ad9d36fb76e51f4831775680bac5383dd0820b38559d2",
}

# Independent original-population pins from the accepted K1 amendment. These
# are not derived from a current descriptor, owner mirror, or generated scene.
# A relocation selects the same named population, never a new input format.
FROZEN_FILE_PINS = {
    "chicago_river_phase1": {
        "ATTRIBUTION.md": ("2ac001901a7f6351a6aea0c281a535f6e06a11148aab50be71d0f800cc314f6b", 2889),
        "README.md": ("ce38e2b6405cf79fcda8c82530db3962d1e3148ff0c65e0241a2f05440a85b1b", 3205),
        "expected/bundle.json": ("524064a993f83bd1c25c6b5b039ba2ee5c11fd5fae3a9a3cb9a8d617a609571d", 7682),
        "expected/checksums.sha256": ("df106db5af972ee7ede787248b3a41430132e46beb5a972dc2f1350695267643", 612),
        "expected/provenance.json": ("93581919376d6f5a84900a95d633d36629f313ea5b6b505a82d2c20ed9f2e758", 2550),
        "expected/rasters/elevation.f32le": ("3697e016c01da5c2f7ed4d9814e7324853f9a145788d93c003a34a3149dfaaea", 443552),
        "expected/rasters/landcover.u8": ("415831163b1b76e794ccb2b578606826906b3e0996d40d2a735dcf46a942dd34", 110888),
        "expected/vectors/buildings.cmo.json": ("b2de362e5928a82d47c63365b120f9a8d1a04bf970ddcea7bea43796d35b1e71", 295042),
        "expected/vectors/hydrology.cmo.json": ("0b867bb74f20edc544459e5793b3962911ce1ea8da1b528ed86a0c05b555a377", 36877),
        "expected/vectors/roads.cmo.json": ("066ade8a55a613191aeddb79e7e8ca33d6eb0afcff38053d8ec74eae39dc7b84", 1565060),
        "input/osm_extract_20260715.json": ("efe1b0d5045ae898b18fa5587df7e477849ef009eb2417c9437f7f2aa64bebd1", 758113),
        "request.json": ("1540ba8c6a9806111a7a475037e0dd5008418fb73aa55027fb78e7073be567d4", 1423),
        "source_manifest.json": ("0613c26b19c0313dd9bc8aef7b2a20de3c6ab5417d4649985cef241cb52abd4b", 3164),
    },
    "eastern_plain_infantry_phase1": {
        "README.zh.md": ("6fd5379107c8b0b151684ddb522419a25d8d81ebbf0af0100f0bd81e90836641", 1698),
        "expected/bundle.json": ("eea7c8bcb37baa31ede236276b390fb01657c3cb8b1564e30467ac83d51f51e2", 7668),
        "expected/checksums.sha256": ("9c5291a4fa147063ef5ad9d36fb76e51f4831775680bac5383dd0820b38559d2", 612),
        "expected/provenance.json": ("9d67f24fbfc7aaf83e319eb60a27f67509bcdaebc65eebeb1978e43c7277bfe2", 2544),
        "expected/rasters/elevation.f32le": ("bdf039fb46ddba2b4df33d859d2bfd4defbcfd550ee60638f3720aee6b93f287", 9168780),
        "expected/rasters/landcover.u8": ("5912fe7633681b356840be010484f62bf06a7b9112b49d23bd018ce9ef8f0ef7", 2292195),
        "expected/vectors/buildings.cmo.json": ("c901c969032a8795ea97b999fd1fc15a2def5eb2b2f220b06f178db31f98d753", 13374),
        "expected/vectors/hydrology.cmo.json": ("945b5517e2665f6a899aa3bff5131e80be17ff0ea9d1bbd4c7161ede483489e3", 4974),
        "expected/vectors/roads.cmo.json": ("2d8d525d6d3f778f142b57de96ab817de2589dbf4ef8977236d51592f3731157", 17906),
        "field_acceptance.json": ("c6439f7b5eb9a9e6cad94a5c7cb521f204cbc19af521e728640d4c259d52e931", 1782),
        "field_overlay.json": ("f116c7c2c405f17be00fe87686c4ab969e76a71f0569ffa710e4c69a4a1714fd", 18056),
        "input/osm_extract_synthetic.json": ("d3360d901c5d45bc98ddcefd65b3f2ddf1d00cf13e6d3af252773a17aaaaec60", 7114),
        "preview/README.zh.md": ("ecc10c69336f5b94318fb655f8e30888ec48ad63e8bdd0abf826cea2e0edcf1a", 933),
        "preview/continuous_field_metrics.json": ("13ccba2b424de7b7c261e0305052f52d08285de67e58befe71afd5a75b64cc1e", 4080),
        "preview/continuous_field_overlay.png": ("a4d0147ba499311ebed0b61f839f31a4690a521b9bf06a6c7f4af37c2c800982", 3019139),
        "preview/static_scene_geometry.json": ("47ff2129d6931425f50296f1644ec8ddb5bd2b4479fa414b92af4cacb291a62e", 39876),
        "preview/static_scene_preview.png": ("fb0a2e341df9694586c3b55a7afdc07df33986498ce2b4c898e5133e6f648968", 1574383),
        "request.json": ("36be56782269bbfb9a9f7bc97c56207195a39e7f1b89ebd8c49377509d55c7ec", 1433),
    },
}

_POPULATION_ROOT = Path(__file__).parent / "fixtures/environment_substrate/arnis_bundle_v1"
FROZEN_VECTOR_FILES = {
    "building": "expected/vectors/buildings.cmo.json",
    "hydrology": "expected/vectors/hydrology.cmo.json",
    "road": "expected/vectors/roads.cmo.json",
}


class FrozenFixtureVerificationError(RuntimeError):
    pass


@dataclass(frozen=True)
class FrozenPopulationEvidence:
    """Authenticated historical assertion bytes, not an Environment manifest."""

    name: str
    root: Path
    snapshots: Mapping[str, RawFileSnapshot]

    def json(self, relative_path: str) -> dict[str, Any]:
        # Only captured, pinned members can be interpreted. In particular no
        # JSON value from one member chooses another path or a raster grid.
        snapshot = self.snapshots[relative_path]
        value = json.loads(snapshot.data)
        if not isinstance(value, dict):
            raise FrozenFixtureVerificationError("frozen assertion member must contain an object")
        return value


def verify_pinned_file(root: Path, relative_path: str, sha256: str, byte_length: int) -> None:
    """Verify an existing source input within its selected fixture root."""
    try:
        pure = portable_resource_path(relative_path)
        path = confine_resolved_resource_path(
            root, root.joinpath(*pure.parts).resolve(strict=True),
        )
    except UnsafeResourcePath:
        raise FrozenFixtureVerificationError("frozen source input path escapes fixture root") from None
    if raw_file_facts(path) != (sha256, byte_length):
        raise FrozenFixtureVerificationError("frozen source input checksum or byte length mismatch")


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


def verify_checksum_manifest(
    bundle_root: Path, *, manifest_sha256: str | None = None,
) -> dict[str, str]:
    """Verify neutral checksum facts; this does not interpret a domain document."""
    checksum_path = bundle_root / "checksums.sha256"
    try:
        confined_checksum_path = _safe_checksum_path(bundle_root, checksum_path.name)
        manifest_snapshot = read_raw_file_snapshot(confined_checksum_path)
        if manifest_sha256 is not None and manifest_snapshot.sha256 != manifest_sha256:
            raise FrozenFixtureVerificationError("frozen checksum envelope digest mismatch")
        lines = manifest_snapshot.data.decode("utf-8").splitlines()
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
    for line in lines:
        digest, separator, relative_path = line.partition("  ")
        if not separator or not _HEX64.fullmatch(digest) or not relative_path:
            raise FrozenFixtureVerificationError(f"invalid checksum line: {line!r}")
        path = _safe_checksum_path(bundle_root, relative_path)
        if relative_path in verified or path in verified_paths:
            raise FrozenFixtureVerificationError(f"duplicate checksum path: {relative_path}")
        actual, _ = raw_file_facts(path)
        if actual != digest:
            raise FrozenFixtureVerificationError(f"checksum mismatch: {relative_path}")
        verified[relative_path] = digest
        verified_paths.add(path)
    return verified


def verify_frozen_population(
    name: str, *, fixture_root: Path | None = None,
) -> FrozenPopulationEvidence:
    """Select one of two exact originals, optionally at a byte-identical relocation.

    The independent literal inventory chooses every path. Descriptor, request,
    checksum and feature documents remain assertion inputs, never selectors for
    additional files, metadata, or admitted runtime objects.
    """
    if name not in FROZEN_FILE_PINS:
        raise FrozenFixtureVerificationError(f"unknown frozen population: {name!r}")
    root = (_POPULATION_ROOT / name if fixture_root is None else Path(fixture_root)).resolve(strict=True)
    snapshots: dict[str, RawFileSnapshot] = {}
    for relative_path, (sha256, size) in FROZEN_FILE_PINS[name].items():
        path = _safe_checksum_path(root, relative_path)
        # The OSM input, original documentation and PNGs need only streaming
        # byte facts. Retention belongs to the literal label, not a confined
        # alias target's suffix. Consume the same authenticated JSON/raw bytes.
        retain = not relative_path.startswith("input/") and (
            Path(relative_path).suffix in {".json", ".f32le", ".u8", ".sha256"}
        )
        if retain:
            snapshot = read_raw_file_snapshot(path)
            actual = snapshot.sha256, snapshot.size
        else:
            actual = raw_file_facts(path)
        if actual[0] != sha256:
            raise FrozenFixtureVerificationError(f"frozen population checksum mismatch: {relative_path}")
        if actual[1] != size:
            raise FrozenFixtureVerificationError(f"frozen population byte length mismatch: {relative_path}")
        if retain:
            snapshots[relative_path] = snapshot

    # Interpret the already authenticated envelope, without a hash-then-reopen
    # handoff. Its members cannot extend the closed literal inventory.
    envelope = snapshots["expected/checksums.sha256"]
    expected = {
        relative.removeprefix("expected/"): sha
        for relative, (sha, _) in FROZEN_FILE_PINS[name].items()
        if relative.startswith("expected/") and relative != "expected/checksums.sha256"
    }
    lines = envelope.data.decode().splitlines()
    actual_members = {path: sha for sha, path in (line.split("  ", 1) for line in lines)}
    if len(lines) != 7 or actual_members != expected or set(expected) != _FROZEN_ENVELOPE_MEMBERS:
        raise FrozenFixtureVerificationError("frozen checksum envelope membership mismatch")
    return FrozenPopulationEvidence(name, root, MappingProxyType(snapshots))
