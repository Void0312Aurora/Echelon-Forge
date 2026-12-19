"""Neutral resource fixtures preserve each source-verifier's path boundary."""

from pathlib import Path

import pytest

from python.scenario.resource_paths import (
    UnsafeResourcePath,
    portable_resource_path,
    resolve_resource_child,
)
from tests.scenario.frozen_arnis_fixture_evidence import (
    FrozenFixtureVerificationError,
    _safe_checksum_path,
)
from tests.scenario.frozen_arnis_import_evidence import (
    _ImportFailure,
    _safe_artifact_path as importer_path,
)
from tests.tools.frozen_arnis_reader_evidence import (
    ContinuousBundleVisualizationError,
    _safe_artifact_path as preview_path,
)


@pytest.mark.parametrize("label", ["C:/external.bin", "D:relative.bin", "nested/C:/external.bin", "./D:relative.bin"])
def test_resource_owner_rejects_drive_qualified_path_portably(tmp_path: Path, label: str) -> None:
    # PurePosixPath alone treats these as relative; Windows interprets a drive.
    with pytest.raises(UnsafeResourcePath, match="not portable"):
        portable_resource_path(label)
    with pytest.raises(_ImportFailure, match="not portable"):
        importer_path(tmp_path, label)
    with pytest.raises(ContinuousBundleVisualizationError, match="unsafe artifact path"):
        preview_path(tmp_path, label)
    with pytest.raises(FrozenFixtureVerificationError, match="unsafe checksum path"):
        _safe_checksum_path(tmp_path, label)


@pytest.mark.parametrize("label", [
    "nested/item.json:alternate",
    "nested/item.json.",
    "nested/item.json ",
    "nested./item.json",
    "nested /item.json",
    "nested/NUL.json",
    "COM1/data.json",
    "nested/report?.json",
    "nested/report*.json",
    "nested/report<.json",
    'nested/report".json',
    "nested/report|.json",
    "nested/report>.json",
    "nested/item\x00.json",
    "nested/item\x1f.json",
])
def test_resource_owner_rejects_nonportable_windows_components(tmp_path: Path, label: str) -> None:
    # A filename accepted on one filesystem must not select an alternate
    # stream, reserved device, or normalization alias on another.
    with pytest.raises(UnsafeResourcePath, match="not portable"):
        portable_resource_path(label)
    with pytest.raises(_ImportFailure, match="not portable"):
        importer_path(tmp_path, label)
    with pytest.raises(ContinuousBundleVisualizationError, match="unsafe artifact path"):
        preview_path(tmp_path, label)
    with pytest.raises(FrozenFixtureVerificationError, match="unsafe checksum path"):
        _safe_checksum_path(tmp_path, label)


def test_resource_owner_preserves_portable_component_spelling(tmp_path: Path) -> None:
    target = tmp_path / "nested directory" / "sample..Unicode-ü.json"
    target.parent.mkdir()
    target.write_bytes(b"neutral")
    label = "nested directory/sample..Unicode-ü.json"
    assert portable_resource_path(label).as_posix() == label
    assert importer_path(tmp_path, label) == target.resolve(strict=True)
    assert preview_path(tmp_path, label) == target.resolve(strict=True)
    assert _safe_checksum_path(tmp_path, label) == target.resolve(strict=True)


def test_resource_owner_path_accepts_strictly_resolved_child(tmp_path: Path) -> None:
    root = tmp_path / "owner"
    root.mkdir()
    target = root / "sample.bin"
    target.write_bytes(b"sample")
    assert importer_path(root, target.name) == target.resolve(strict=True)
    assert preview_path(root, target.name) == target.resolve(strict=True)
    assert _safe_checksum_path(root, target.name) == target.resolve(strict=True)


def test_resource_owner_resolved_escape_keeps_owner_diagnostics(tmp_path: Path) -> None:
    root = tmp_path / "owner"
    root.mkdir()
    # A sibling with the same name prefix still lies outside the owner's root.
    sibling = tmp_path / "owner-outside"
    sibling.mkdir()
    target = sibling / "sample.bin"
    target.write_bytes(b"sample")
    alias = root / "alias.bin"
    try:
        alias.symlink_to(target)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"file symlinks unavailable: {exc}")
    with pytest.raises(_ImportFailure, match="artifact resolves outside the bundle") as info:
        importer_path(root, alias.name)
    assert info.value.code == "environment_substrate_arnis_artifact_path_invalid"
    with pytest.raises(ContinuousBundleVisualizationError, match="artifact path escapes bundle"):
        preview_path(root, alias.name)
    with pytest.raises(FrozenFixtureVerificationError, match="checksum path escapes bundle"):
        _safe_checksum_path(root, alias.name)


def test_resource_owner_candidate_resolution_io_keeps_owner_diagnostics(tmp_path: Path) -> None:
    with pytest.raises(_ImportFailure, match="artifact does not exist") as info:
        importer_path(tmp_path, "missing.bin")
    assert info.value.code == "environment_substrate_arnis_artifact_path_invalid"
    with pytest.raises(ContinuousBundleVisualizationError, match="failed to resolve artifact"):
        preview_path(tmp_path, "missing.bin")
    with pytest.raises(FileNotFoundError):
        _safe_checksum_path(tmp_path, "missing.bin")


def test_resource_owner_root_resolution_io_is_separate_from_candidate_io(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "owner"
    root.mkdir()
    target = root / "sample.bin"
    target.write_bytes(b"sample")
    original = Path.resolve

    def root_unavailable(path: Path, *, strict: bool = False) -> Path:
        if path == root:
            raise FileNotFoundError("owner root unavailable")
        return original(path, strict=strict)

    monkeypatch.setattr(Path, "resolve", root_unavailable)
    # Importer's translated IO is only the candidate-selection phase;
    # Preview translates both phases and the checksum path keeps raw IO.
    with pytest.raises(FileNotFoundError, match="owner root unavailable"):
        importer_path(root, target.name)
    with pytest.raises(ContinuousBundleVisualizationError, match="failed to resolve artifact"):
        preview_path(root, target.name)
    with pytest.raises(FileNotFoundError, match="owner root unavailable"):
        _safe_checksum_path(root, target.name)

@pytest.mark.parametrize("label", ["sample.bin", "nested/../sample.bin", "./sample.bin"])
def test_resource_child_keeps_existing_nonstrict_resolution(tmp_path: Path, label: str) -> None:
    # The owner, not the path helper, decides whether a selected file exists.
    root = tmp_path / "not-created"
    assert resolve_resource_child(root, label) == (root / "sample.bin").resolve()


@pytest.mark.parametrize("reference", ["root", "sibling", "symlink"])
def test_resource_child_rejects_non_descendants(tmp_path: Path, reference: str) -> None:
    root = tmp_path / "owner"
    root.mkdir()
    sibling = tmp_path / "owner-outside"
    sibling.mkdir()
    external = sibling / "sample.bin"
    external.write_bytes(b"neutral")
    if reference == "root":
        label = "."
    elif reference == "sibling":
        label = str(external)
    else:
        link = root / "alias.bin"
        try:
            link.symlink_to(external)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f"file symlinks unavailable: {exc}")
        label = link.name
    with pytest.raises(UnsafeResourcePath, match="escapes root"):
        resolve_resource_child(root, label)

def test_resource_child_strict_resolution_keeps_direct_open_failure(tmp_path: Path):
    target = tmp_path / "sample.bin"
    target.write_bytes(b"neutral")
    label = "missing/../sample.bin"
    assert resolve_resource_child(tmp_path, label) == target.resolve()
    # Compare with the previous direct open on this filesystem; Windows may
    # normalize traversal spelling differently from POSIX.
    try:
        (tmp_path / label).read_bytes()
    except OSError:
        with pytest.raises(OSError):
            resolve_resource_child(tmp_path, label, strict=True)
    else:
        assert resolve_resource_child(tmp_path, label, strict=True) == target.resolve()
    assert resolve_resource_child(tmp_path, target.name, strict=True) == target.resolve()


def test_resource_child_strict_symlink_loop_maps_io_failure(tmp_path: Path):
    link = tmp_path / "loop.bin"
    try:
        link.symlink_to(link.name)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"file symlinks unavailable: {exc}")
    with pytest.raises(OSError):
        resolve_resource_child(tmp_path, link.name, strict=True)
