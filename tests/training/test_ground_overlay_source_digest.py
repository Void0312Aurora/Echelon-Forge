"""Source-only raw provenance checks; no native extension or model execution."""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest


@pytest.fixture
def owner(monkeypatch: pytest.MonkeyPatch):
    # Load the actual owner source without the package's unrelated native
    # adapter imports. Give the source its real relative resource dependency,
    # without executing the Ground package's native __init__.
    root = Path(__file__).resolve().parents[2] / "python/rl/ground"
    package_name = "_ground_overlay_source_digest_under_test"
    package = ModuleType(package_name)
    package.__path__ = [str(root)]
    monkeypatch.setitem(sys.modules, package_name, package)
    for name in ("fixture_resources", "infantry_proxy"):
        full_name = f"{package_name}.{name}"
        spec = importlib.util.spec_from_file_location(full_name, root / f"{name}.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, full_name, module)
        spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("data", [b"", b"neutral\r\n\x00", b"neutral\n"])
def test_source_digest_preserves_exact_bytes(owner, tmp_path: Path, data: bytes):
    target = tmp_path / "source.bin"
    target.write_bytes(data)
    overlay = {"source": {"path": target.name, "sha256": hashlib.sha256(data).hexdigest()}}
    owner.GroundFieldProxy._verify_overlay_source(tmp_path, overlay)
    target.write_bytes(data + b"modified")
    with pytest.raises(owner.GroundInfantryProxyError, match="overlay source digest does not match provenance"):
        owner.GroundFieldProxy._verify_overlay_source(tmp_path, overlay)


def test_source_digest_retains_missing_source_diagnostic(owner, tmp_path: Path):
    overlay = {"source": {"path": "missing.bin", "sha256": "0" * 64}}
    with pytest.raises(owner.GroundInfantryProxyError, match="overlay source is missing"):
        owner.GroundFieldProxy._verify_overlay_source(tmp_path, overlay)


@pytest.mark.parametrize("reference", ["absolute", "relative", "symlink"])
def test_source_verifier_confines_existing_candidates(owner, tmp_path: Path, reference: str):
    root = tmp_path / "fixture"
    root.mkdir()
    outside = tmp_path / "external.bin"
    data = b"neutral outside source"
    outside.write_bytes(data)
    if reference == "absolute":
        label = str(outside)
    elif reference == "relative":
        label = "../external.bin"
    else:
        label = "link.bin"
        try:
            (root / label).symlink_to(outside)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f"file symlinks unavailable: {exc}")
    overlay = {"source": {"path": label, "sha256": hashlib.sha256(data).hexdigest()}}
    with pytest.raises(owner.GroundInfantryProxyError, match="overlay source escapes fixture root"):
        owner.GroundFieldProxy._verify_overlay_source(root, overlay)


def test_source_verifier_preserves_input_candidate_precedence(owner, tmp_path: Path):
    inputs = tmp_path / "input"
    inputs.mkdir()
    (inputs / "source.bin").write_bytes(b"first")
    (tmp_path / "source.bin").write_bytes(b"second")
    overlay = {"source": {"path": "source.bin", "sha256": hashlib.sha256(b"first").hexdigest()}}
    owner.GroundFieldProxy._verify_overlay_source(tmp_path, overlay)


def test_source_verifier_streams_digest_only_input(owner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # A provenance-only check has no decoder that needs the whole payload.
    data = b"neutral\r\n\x00" * 120_000
    (tmp_path / "source.bin").write_bytes(data)
    overlay = {"source": {"path": "source.bin", "sha256": hashlib.sha256(data).hexdigest()}}

    def disallow_materialization(self):
        raise AssertionError("digest-only verification must not materialize the entire file")

    monkeypatch.setattr(Path, "read_bytes", disallow_materialization)
    owner.GroundFieldProxy._verify_overlay_source(tmp_path, overlay)

def test_fixture_proxy_keeps_source_verification_after_fixed_snapshot_reads(owner, monkeypatch):
    resources = sys.modules[f"{owner.__package__}.fixture_resources"]
    root = resources.DEFAULT_FIXTURE_DIR
    calls = []
    verify = owner.GroundFieldProxy._verify_overlay_source

    def verify_source(selected_root, overlay):
        calls.append(selected_root)
        verify(selected_root, overlay)

    monkeypatch.setattr(owner.GroundFieldProxy, "_verify_overlay_source", verify_source)
    proxy = owner.GroundFieldProxy.from_fixture(root)
    assert calls == [root.resolve()]
    assert not proxy.elevation.flags.writeable
    assert not proxy.landcover.flags.writeable
