"""Source-only checks of the fixed Ground snapshots and independent predictor."""

from __future__ import annotations

import importlib.util
import shutil
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import numpy as np
import pytest


@pytest.fixture
def owners(monkeypatch: pytest.MonkeyPatch):
    # Load the actual pure-Python owners with their relative imports, without
    # running Ground.__init__ and its unrelated native command/probe imports.
    root = Path(__file__).resolve().parents[2] / "python/rl/ground"
    package_name = "_ground_fixture_resources_under_test"
    package = ModuleType(package_name)
    package.__path__ = [str(root)]
    monkeypatch.setitem(sys.modules, package_name, package)
    modules = {}
    for name in (
        "fixture_resources",
        "fixture_geometry",
        "fixture_case_contract",
        "fixture_map",
        "fixture_case_derivers",
        "fixture_cases",
        "infantry_proxy",
    ):
        full_name = f"{package_name}.{name}"
        spec = importlib.util.spec_from_file_location(full_name, root / f"{name}.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, full_name, module)
        spec.loader.exec_module(module)
        modules[name] = module
    return SimpleNamespace(**modules)


def _copy_member(resources, root: Path, label: str) -> Path:
    target = root / label
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(resources.DEFAULT_FIXTURE_DIR / label, target)
    return target


def test_fixed_rasters_are_owned_read_only_snapshots(owners):
    resources = owners.fixture_resources
    elevation, landcover = resources.read_terrain_snapshots(resources.DEFAULT_FIXTURE_DIR)
    assert (elevation.size, elevation.sha256) == (
        9_168_780, "bdf039fb46ddba2b4df33d859d2bfd4defbcfd550ee60638f3720aee6b93f287"
    )
    assert (landcover.size, landcover.sha256) == (
        2_292_195, "5912fe7633681b356840be010484f62bf06a7b9112b49d23bd018ce9ef8f0ef7"
    )
    assert not np.frombuffer(elevation.data, dtype="<f4").flags.writeable
    assert not np.frombuffer(landcover.data, dtype="u1").flags.writeable


def test_relocated_fixed_member_is_pinned_before_decoding(owners, tmp_path: Path):
    resources = owners.fixture_resources
    label = "field_acceptance.json"
    target = _copy_member(resources, tmp_path, label)
    before = resources.read_fixture_snapshot(tmp_path, label)
    # Preserve length to exercise the digest check independently of the size.
    target.write_bytes(bytes([before.data[0] ^ 1]) + before.data[1:])
    with pytest.raises(resources.FixtureResourceError, match="does not match frozen bytes"):
        resources.read_fixture_snapshot(tmp_path, label)
    assert before.data[0:1] == b"{"


@pytest.mark.parametrize("change", ["truncate", "append"])
def test_fixed_member_size_mismatch_fails_closed(owners, tmp_path: Path, change: str):
    resources = owners.fixture_resources
    label = "expected/rasters/landcover.u8"
    target = _copy_member(resources, tmp_path, label)
    data = target.read_bytes()
    target.write_bytes(data[:-1] if change == "truncate" else data + b"\x00")
    with pytest.raises(resources.FixtureResourceError, match="does not match frozen bytes"):
        resources.read_fixture_snapshot(tmp_path, label)


@pytest.mark.parametrize("kind", ["missing", "directory"])
def test_required_member_io_failure_has_owner_error(owners, tmp_path: Path, kind: str):
    resources = owners.fixture_resources
    label = "field_acceptance.json"
    if kind == "directory":
        (tmp_path / label).mkdir()
    with pytest.raises(resources.FixtureResourceError, match="failed to read Eastern fixture member"):
        resources.read_fixture_snapshot(tmp_path, label)


@pytest.mark.parametrize("label", ["../field_acceptance.json", "./field_acceptance.json", "arbitrary.json"])
def test_fixed_selection_never_opens_unknown_labels(owners, tmp_path: Path, monkeypatch, label: str):
    resources = owners.fixture_resources

    def unexpected_read(_path):
        raise AssertionError("unknown selections must not reach the byte consumer")

    monkeypatch.setattr(resources, "read_raw_file_snapshot", unexpected_read)
    with pytest.raises(resources.FixtureResourceError, match="unrecognized Eastern fixture member"):
        resources.read_fixture_snapshot(tmp_path, label)


def test_fixed_selection_rejects_outside_symlink_before_read(owners, tmp_path: Path, monkeypatch):
    resources = owners.fixture_resources
    root = tmp_path / "fixture"
    root.mkdir()
    outside = _copy_member(resources, tmp_path / "outside", "field_acceptance.json")
    try:
        (root / "field_acceptance.json").symlink_to(outside)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"file symlinks unavailable: {exc}")

    def unexpected_read(_path):
        raise AssertionError("outside symlinks must not reach the byte consumer")

    monkeypatch.setattr(resources, "read_raw_file_snapshot", unexpected_read)
    with pytest.raises(resources.FixtureResourceError, match="escapes root"):
        resources.read_fixture_snapshot(root, "field_acceptance.json")


def test_decoders_consume_the_verified_owned_bytes_not_the_replaced_path(owners, tmp_path: Path, monkeypatch):
    resources = owners.fixture_resources
    label = resources.frozen.RASTER_FILES["elevation"][0]
    target = _copy_member(resources, tmp_path, label)
    read_snapshot = resources.read_raw_file_snapshot
    calls = []

    def replace_after_read(path: Path):
        snapshot = read_snapshot(path)
        calls.append(path)
        path.write_bytes(b"replaced after the single read")
        return snapshot

    monkeypatch.setattr(resources, "read_raw_file_snapshot", replace_after_read)
    snapshot = resources.read_fixture_snapshot(tmp_path, label)
    values = np.frombuffer(snapshot.data, dtype="<f4").reshape((1335, 1717))
    assert calls == [target.resolve()]
    assert np.isfinite(values).all()
    assert snapshot.size == 9_168_780
    assert target.read_bytes() == b"replaced after the single read"


@pytest.mark.parametrize("label", ["expected/bundle.json", "expected/vectors/roads.cmo.json", "field_acceptance.json"])
def test_real_fixture_corruption_fails_before_case_prediction(owners, tmp_path: Path, label: str):
    resources = owners.fixture_resources
    # Copy only the members the two owners actually consume; previews remain
    # historical evidence, not an installation dependency for these readers.
    for member in resources.frozen.FIXED_FILES:
        if member.startswith("expected/") or member in {"field_acceptance.json", "field_overlay.json"}:
            _copy_member(resources, tmp_path, member)
    target = tmp_path / label
    target.write_bytes(target.read_bytes() + b" ")
    with pytest.raises(owners.fixture_cases.FixtureCaseError, match="does not match frozen bytes"):
        owners.fixture_cases.ArnisInfantryFixture(tmp_path)
    with pytest.raises(owners.infantry_proxy.GroundInfantryProxyError, match="does not match frozen bytes"):
        owners.infantry_proxy.GroundFieldProxy.from_fixture(tmp_path)


def test_case_prediction_uses_literal_vectors_without_descriptor_or_vector_decoding(owners, monkeypatch):
    fixture_map = owners.fixture_map
    resources = owners.fixture_resources
    labels = []
    read_json = fixture_map._read_json

    def read_field_contract(root: Path, label: str):
        labels.append(label)
        return read_json(root, label)

    monkeypatch.setattr(fixture_map, "_read_json", read_field_contract)
    fixture = fixture_map.ArnisInfantryFixture(resources.DEFAULT_FIXTURE_DIR)
    assert labels == ["field_acceptance.json", "field_overlay.json"]
    assert fixture.shape == (1335, 1717)
    assert (len(fixture.hydrology), len(fixture.bridges), len(fixture.buildings)) == (2, 1, 4)
    assert fixture.first_block((-200.0, 0.0), (200.0, 0.0)) is None
    assert fixture.first_block((-200.0, 100.0), (200.0, 100.0)).reason == "water_transition_blocked"
    assert not fixture.elevation.flags.writeable
    assert not fixture.landcover.flags.writeable


def test_vector_attributes_are_detached_between_verified_constructions(owners):
    fixture_type = owners.fixture_map.ArnisInfantryFixture
    first = fixture_type()
    second = fixture_type()
    for name in ("hydrology", "buildings", "bridges"):
        attributes = getattr(first, name)[0].attributes
        assert attributes is not getattr(second, name)[0].attributes
        attributes["local_annotation"] = {"labels": ["first only"]}
    third = fixture_type()
    for name in ("hydrology", "buildings", "bridges"):
        assert "local_annotation" not in getattr(second, name)[0].attributes
        assert "local_annotation" not in getattr(third, name)[0].attributes
    # Exercise recursive detachment independently of the current literal keys.
    source = {"nested": {"labels": ["original"]}}
    feature = owners.fixture_map.VectorFeature("test", (), 0.0, False, source)
    feature.attributes["nested"]["labels"].append("local")
    assert source == {"nested": {"labels": ["original"]}}
    assert not third.elevation.flags.writeable
    assert not third.landcover.flags.writeable


def test_proxy_metadata_is_detached_between_verified_constructions(owners):
    proxy_type = owners.infantry_proxy.GroundFieldProxy
    root = owners.fixture_resources.DEFAULT_FIXTURE_DIR
    first = proxy_type.from_fixture(root)
    second = proxy_type.from_fixture(root)
    original = second.elevation_metadata["origin_xy_m"][0]
    first.elevation_metadata["origin_xy_m"][0] += 100.0
    first.elevation_metadata["lineage"]["source_stage"] = "local annotation"
    first.overlay["evidence"]["metadata_only"] = False
    first.acceptance["valid"] = False
    third = proxy_type.from_fixture(root)
    assert second.elevation_metadata["origin_xy_m"][0] == original
    assert third.elevation_metadata == second.elevation_metadata
    assert third.overlay == second.overlay
    assert third.acceptance == second.acceptance
    assert not third.elevation.flags.writeable
    assert not third.landcover.flags.writeable


def test_case_order_and_parameters_preserve_the_verified_pre_cutover_population(owners):
    cases = owners.fixture_cases
    fixture = cases.ArnisInfantryFixture()
    derived = cases.derive_acceptance_cases(fixture, goal_radius_m=5.0)
    # Measured against the original descriptor/vector reader before its
    # retirement. This pins the complete ordered records, not native outcomes.
    assert len(derived) == 26
    assert cases.case_parameters_digest(derived) == (
        "674641a9fc48cabf42840d576d9a50578b5cf143d31d4805da46a902234707e2"
    )
