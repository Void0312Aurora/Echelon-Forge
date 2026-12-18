"""Source-only raw provenance checks; no native extension or model execution."""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path

import pytest


@pytest.fixture
def owner(monkeypatch: pytest.MonkeyPatch):
    # Load the actual owner source without the package's unrelated native
    # adapter imports. The isolated check uses only the static byte verifier.
    source = Path(__file__).resolve().parents[2] / "python/rl/ground/infantry_proxy.py"
    name = "_ground_overlay_source_digest_under_test"
    spec = importlib.util.spec_from_file_location(name, source)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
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

def test_proxy_resource_path_is_selected_before_byte_consumer(owner, tmp_path: Path, monkeypatch):
    # Use a neutral file and a sentinel reader, not raster interpretation.
    root = tmp_path / "owner"
    root.mkdir()
    target = root / "sample.bin"
    target.write_bytes(b"neutral")
    sentinel = object()
    calls = []

    def read_file(path, **kwargs):
        calls.append(path)
        return sentinel

    monkeypatch.setattr(owner.np, "memmap", read_file)
    assert owner.GroundFieldProxy._load_raster(root, {"path": "./sample.bin", "shape": [1, 1]}, "u1") is sentinel
    assert calls == [target.resolve()]
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"neutral")
    with pytest.raises(owner.GroundInfantryProxyError, match="raster path is missing or escapes bundle"):
        owner.GroundFieldProxy._load_raster(root, {"path": "../outside.bin", "shape": [1, 1]}, "u1")
    assert calls == [target.resolve()]
