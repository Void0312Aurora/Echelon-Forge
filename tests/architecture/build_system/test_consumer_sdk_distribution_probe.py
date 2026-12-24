"""Synthetic structural negatives; real backend artifacts and pip gates run in CI."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path
import subprocess
import tarfile
import zipfile

import pytest

from tests.architecture.build_system import consumer_sdk_distribution_probe as probe
from tests.architecture.build_system.test_wheel_archive_probe import _record
from tests.architecture.build_system.wheel_archive_probe import SDK_DISTRIBUTION, SDK_VERSION


@pytest.fixture
def sdk_source(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    source = {
        "LICENSE": b"license\n",
        "sdk/python/pyproject.toml": b"[project]\n",
        "echelon_forge_sdk/__init__.py": b"",
        "echelon_forge_sdk/client/__init__.py": b"",
        "echelon_forge_sdk/contracts/__init__.py": b"",
        "echelon_forge_sdk/composition/__init__.py": b"",
        "echelon_forge_sdk/composition/shared.py": b"VALUE = 1\n",
        "echelon_forge_sdk/README.md": b"docs\n",
    }
    for name, raw in source.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "-c", "commit.gpgsign=false", "commit", "-qm", "test"], check=True)
    return root, source


def _metadata():
    return (f"Name: {SDK_DISTRIBUTION}\nVersion: {SDK_VERSION}\nRequires-Python: >=3.10\n").encode()


def _sdk_archive(path, files):
    record_name = f"{probe.METADATA_ROOT}/RECORD"
    # Reuse the same RECORD fixture, with the actual product metadata path.
    record = _record(files).replace("sample-1.dist-info/RECORD", record_name)
    with zipfile.ZipFile(path, "w") as archive:
        for name, raw in files.items():
            archive.writestr(name, raw)
        archive.writestr(record_name, record)
    return path


@pytest.fixture
def sdk_wheel_files(sdk_source, monkeypatch):
    _, source = sdk_source
    monkeypatch.setattr(probe, "REPOSITORY_ONLY_RESOURCES", ())
    # The existing full source admission has its own extensive exact Git tests;
    # this fixture targets only the distinct product wheel gate.
    monkeypatch.setattr(probe, "verify_production_archive_scope", lambda *args: {"archive_sha256": "archive"})
    return {
        **{name: raw for name, raw in source.items() if name.startswith("echelon_forge_sdk/")},
        f"{probe.METADATA_ROOT}/licenses/LICENSE": source["LICENSE"],
        f"{probe.METADATA_ROOT}/METADATA": _metadata(),
        f"{probe.METADATA_ROOT}/WHEEL": b"Root-Is-Purelib: true\nTag: py3-none-any\n",
        f"{probe.METADATA_ROOT}/top_level.txt": b"echelon_forge_sdk\n",
    }


@pytest.mark.parametrize("change", ["none", "wrong-version", "dependency", "native", "wrong-tag", "owner", "changed-doc", "missing-doc"])
def test_sdk_wheel_exact_product_scope(sdk_source, sdk_wheel_files, tmp_path, change):
    root, _ = sdk_source
    metadata = f"{probe.METADATA_ROOT}/METADATA"
    if change == "wrong-version":
        sdk_wheel_files[metadata] = _metadata().replace(SDK_VERSION.encode(), b"9.9.9")
    elif change == "dependency":
        sdk_wheel_files[metadata] += b"Requires-Dist: cmo\n"
    elif change == "native":
        sdk_wheel_files["ef_py.so"] = b"synthetic native"
    elif change == "wrong-tag":
        sdk_wheel_files[f"{probe.METADATA_ROOT}/WHEEL"] = b"Root-Is-Purelib: false\nTag: cp312-none-any\n"
    elif change == "owner":
        sdk_wheel_files["python/__init__.py"] = b""
    elif change == "changed-doc":
        sdk_wheel_files["echelon_forge_sdk/README.md"] = b"changed"
    elif change == "missing-doc":
        sdk_wheel_files.pop("echelon_forge_sdk/README.md")
    wheel = _sdk_archive(tmp_path / "sdk.whl", sdk_wheel_files)
    if change == "none":
        receipt = probe.verify_sdk_wheel(root, wheel, "HEAD", tmp_path / "selected.tar.gz")
        assert receipt["sdk_archive_scope"] == "passed"
        assert receipt["full_wheel_qualification"]
        assert not receipt["standalone_distribution_qualified"]
    else:
        with pytest.raises(ValueError):
            probe.verify_sdk_wheel(root, wheel, "HEAD", tmp_path / "selected.tar.gz")


@pytest.mark.parametrize("change", ["none", "tamper", "extra", "omit", "dependency"])
def test_sdk_source_archive_inventory(sdk_source, tmp_path, change):
    _, raw_source = sdk_source
    files = {(name.removeprefix("sdk/python/")): raw for name, raw in raw_source.items()}
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()}
    files.update({
        "PKG-INFO": _metadata(),
        "setup.cfg": b"",
        f"{probe.EGG_INFO}/PKG-INFO": _metadata(),
        f"{probe.EGG_INFO}/SOURCES.txt": b"",
        f"{probe.EGG_INFO}/dependency_links.txt": b"",
        f"{probe.EGG_INFO}/top_level.txt": b"echelon_forge_sdk\n",
    })
    if change == "tamper":
        files["echelon_forge_sdk/README.md"] = b"changed"
    elif change == "extra":
        files["python/owner.py"] = b""
    elif change == "omit":
        files.pop("echelon_forge_sdk/README.md")
    elif change == "dependency":
        files["PKG-INFO"] += b"Requires-Dist: cmo\n"
    archive = tmp_path / "sdk.tar.gz"
    with tarfile.open(archive, "w:gz") as output:
        for name, raw in files.items():
            item = tarfile.TarInfo(f"{probe.SDIST_NAME}/{name}")
            item.size = len(raw)
            output.addfile(item, io.BytesIO(raw))
    if change == "none":
        extracted = probe._verify_sdk_sdist(archive, hashes, tmp_path / "extracted")
        assert (extracted / "LICENSE").read_bytes() == b"license\n"
    else:
        with pytest.raises(ValueError):
            probe._verify_sdk_sdist(archive, hashes, tmp_path / "extracted")
