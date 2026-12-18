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
