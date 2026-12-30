from __future__ import annotations

import base64
import csv
import gzip
import hashlib
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import zipfile

import pytest

from tests.architecture.build_system import repository_only_sdist_probe, wheel_archive_probe
from tests.architecture.build_system.sdist_wheel_stage import extract_verified_source
from tests.architecture.build_system.source_only_sdist_probe import PRODUCTION_RESOURCE_MEMBERS
from tests.architecture.composition.authoring_owner_consumer import _linux_backend_paths, _verify_installed_catalog
from tests.architecture.build_system.wheel_archive_probe import (
    inspect_record, verify_common_source, verify_production_wheel,
)


RECORD = "sample-1.dist-info/RECORD"
REPOSITORY_ONLY_POLICY = "examples/policies/air_basic_mission_linear.py"


def _record(files: dict[str, bytes]) -> str:
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    for name, raw in files.items():
        value = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode("ascii").rstrip("=")
        writer.writerow((name, f"sha256={value}", len(raw)))
    writer.writerow((RECORD, "", ""))
    return text.getvalue()


def _wheel(path: Path, files: dict[str, bytes], record: str | None = None) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, raw in files.items():
            archive.writestr(name, raw)
        archive.writestr(RECORD, record if record is not None else _record(files))
    return path


@pytest.fixture
def source(tmp_path: Path) -> tuple[Path, dict[str, bytes]]:
    repo = tmp_path / "repo"
    repo.mkdir()
    files = {
        "python/__init__.py": b"",
        "python/composition/__init__.py": b"",
        "python/composition/sample.py": b"VALUE = 1\n",
    }
    for name, raw in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    (repo / "repository-only.txt").write_bytes(b"historical")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
         "-c", "commit.gpgsign=false", "commit", "-qm", "test"],
        check=True,
    )
    return repo, files


def test_exact_source_and_record_against_git(source: tuple[Path, dict[str, bytes]], tmp_path: Path) -> None:
    repo, files = source
    wheel = _wheel(tmp_path / "sample.whl", {**files, "sample-1.dist-info/METADATA": b"Name: sample\n"})
    (repo / "python/composition/sample.py").write_bytes(b"VALUE = 2\n")
    receipt = verify_common_source(repo, wheel, "HEAD", ("repository-only.txt",))
    assert receipt["wheel_archive_integrity"] == "passed"
    assert receipt["record_hashed_members"] == 4
    assert set(receipt["exact_common_source_members"]) == set(files)
    assert not receipt["full_wheel_qualification"]


@pytest.mark.parametrize(
    ("update", "reason"),
    [
        ({"python/composition/sample.py": b"VALUE = 2\n"}, "differs from Git"),
        ({"python/composition/extra.py": b""}, "member inventory mismatch"),
        ({"repository-only.txt": b"historical"}, "repository-only resource present"),
    ],
)
def test_reject_incorrect_wheel_source(
    source: tuple[Path, dict[str, bytes]], tmp_path: Path, update: dict[str, bytes], reason: str,
) -> None:
    repo, files = source
    wheel = _wheel(tmp_path / "sample.whl", {**files, **update})
    with pytest.raises(ValueError, match=reason):
        verify_common_source(repo, wheel, "HEAD", ("repository-only.txt",))


def test_record_detects_tampered_member(tmp_path: Path) -> None:
    files = {"sample.py": b"new"}
    wheel = _wheel(tmp_path / "sample.whl", files, _record({"sample.py": b"old"}))
    with zipfile.ZipFile(wheel) as archive, pytest.raises(ValueError, match="digest/size mismatch"):
        inspect_record(archive)


def test_record_detects_missing_entry(tmp_path: Path) -> None:
    wheel = _wheel(tmp_path / "sample.whl", {"sample.py": b"data"}, _record({}))
    with zipfile.ZipFile(wheel) as archive, pytest.raises(ValueError, match="inventory differs"):
        inspect_record(archive)


def test_record_rejects_duplicate_archive_member(tmp_path: Path) -> None:
    wheel = _wheel(tmp_path / "sample.whl", {"sample.py": b"data"})
    with zipfile.ZipFile(wheel, "a") as archive, pytest.warns(UserWarning, match="Duplicate name"):
        archive.writestr("sample.py", b"other")
    with zipfile.ZipFile(wheel) as archive, pytest.raises(ValueError, match="duplicate wheel member"):
        inspect_record(archive)


def test_record_rejects_unsafe_member(tmp_path: Path) -> None:
    wheel = _wheel(tmp_path / "sample.whl", {"../invalid": b"data"})
    with zipfile.ZipFile(wheel) as archive, pytest.raises(ValueError, match="invalid archive path"):
        inspect_record(archive)


def test_rejects_untracked_exclusion(source: tuple[Path, dict[str, bytes]], tmp_path: Path) -> None:
    repo, files = source
    wheel = _wheel(tmp_path / "sample.whl", files)
    with pytest.raises(ValueError, match="resource is not tracked"):
        verify_common_source(repo, wheel, "HEAD", ("untracked.txt",))


@pytest.fixture
def production_source(source: tuple[Path, dict[str, bytes]]) -> tuple[Path, dict[str, bytes]]:
    repo, files = source
    added = {
        "LICENSE": b"source license\n",
        "python/scenario/reader.py": b"VALUE = 7\n",
        "python/simulation/composition/contracts/sample.json": b'{"type":"object"}\n',
        "gym_envs/reader.py": b"VALUE = 8\n",
        "examples/config/database/sample.json": b'{"units":[]}\n',
        "scenarios/test/sample.json": b'{"entities":[]}\n',
        **{name: b'{"version":1}\n' for name in sorted(PRODUCTION_RESOURCE_MEMBERS)},
        REPOSITORY_ONLY_POLICY: b"repository example\n",
    }
    for name, raw in added.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
         "-c", "commit.gpgsign=false", "commit", "-qm", "production resources"], check=True,
    )
    return repo, {
        **files, **{name: raw for name, raw in added.items() if name not in {"LICENSE", REPOSITORY_ONLY_POLICY}},
        "sample-1.dist-info/licenses/LICENSE": added["LICENSE"],
        "sample-1.dist-info/METADATA": b"Name: cmo\nVersion: 0.2.0\n",
        "sample-1.dist-info/WHEEL": b"Wheel-Version: 1.0\n",
        "ef_py.cpython-311-x86_64-linux-gnu.so": b"native extension",
        "lib/libef_facade_backend.so": b"native backend",
    }


def test_production_receipt_binds_native_and_common_members_to_one_wheel(
    production_source: tuple[Path, dict[str, bytes]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo, files = production_source
    wheel = _wheel(tmp_path / "production.whl", files)
    selected = hashlib.sha256(wheel.read_bytes()).hexdigest()
    backend = "lib/libef_facade_backend.so"
    inspections = []

    def publish_next_after_record(archive):
        inventory = inspect_record(archive)
        inspections.append(inventory[backend])
        _wheel(wheel, {**files, backend: b"next build"})
        return inventory

    with monkeypatch.context() as patch:
        patch.setattr(wheel_archive_probe, "inspect_record", publish_next_after_record)
        result = verify_production_wheel(repo, wheel, "HEAD", ("repository-only.txt",))
    facts = hashlib.sha256(files[backend]).hexdigest(), len(files[backend])
    assert inspections == [facts]
    assert result["wheel_sha256"] == selected != hashlib.sha256(wheel.read_bytes()).hexdigest()
    assert result["native_artifacts"][backend] == {"sha256": facts[0], "bytes": facts[1]}
    next_result = verify_production_wheel(repo, wheel, "HEAD", ("repository-only.txt",))
    assert next_result["native_artifacts"][backend]["sha256"] == hashlib.sha256(b"next build").hexdigest()
    assert next_result["wheel_sha256"] == hashlib.sha256(wheel.read_bytes()).hexdigest()


def test_production_inventory_covers_every_installed_source_and_resource(
    production_source: tuple[Path, dict[str, bytes]], tmp_path: Path,
) -> None:
    repo, files = production_source
    wheel = _wheel(tmp_path / "production.whl", files)
    (repo / "python/scenario/reader.py").write_bytes(b"unrelated local changes")
    report = verify_production_wheel(repo, wheel, "HEAD", ("repository-only.txt",))
    assert report["production_archive_scope"] == "passed"
    assert set(report["exact_installed_source_members"]) == {
        name for name in files if name.startswith(("python/", "gym_envs/", "examples/", "scenarios/"))
    } | {"sample-1.dist-info/licenses/LICENSE"}
    assert len(report["native_artifacts"]) == 2
    assert not report["installed_runtime_qualified"]


@pytest.mark.parametrize("member", [
    "python/scenario/reader.py", "gym_envs/reader.py",
    "python/simulation/composition/contracts/sample.json",
    "examples/config/database/sample.json", "scenarios/test/sample.json",
    *sorted(PRODUCTION_RESOURCE_MEMBERS),
])
@pytest.mark.parametrize("operation", ["omit", "change"])
def test_production_inventory_rejects_owner_or_resource_drift(
    production_source: tuple[Path, dict[str, bytes]], tmp_path: Path, member: str, operation: str,
) -> None:
    repo, original = production_source
    files = dict(original)
    if operation == "omit":
        del files[member]
    else:
        files[member] = b"modified"
    wheel = _wheel(tmp_path / "production.whl", files)
    with pytest.raises(ValueError, match="installed source/resource"):
        verify_production_wheel(repo, wheel, "HEAD", ("repository-only.txt",))


@pytest.mark.parametrize("member", [
    "tools/environment/arnis/reader.py", "ef_py_diagnostics.cpython-311-x86_64-linux-gnu.so",
    "lib/libef_core.a", "tests/fixtures/terrain.bin", REPOSITORY_ONLY_POLICY,
])
def test_production_inventory_rejects_unpromised_members(
    production_source: tuple[Path, dict[str, bytes]], tmp_path: Path, member: str,
) -> None:
    repo, files = production_source
    wheel = _wheel(tmp_path / "production.whl", {**files, member: b"extra"})
    with pytest.raises(ValueError, match="unexpected or missing production wheel members"):
        verify_production_wheel(repo, wheel, "HEAD", ("repository-only.txt",))


@pytest.mark.parametrize("caller", ["repository-probe", "source-stage", "wheel-probe"])
@pytest.mark.parametrize("change", [
    "none", "missing-cmake", "missing-pyproject", "missing-both",
    "changed-control", "omitted-control", "changed-bytes", "changed-mode", "addition",
])
def test_all_strict_source_admissions_share_controls_and_scope(
    production_source: tuple[Path, dict[str, bytes]], tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch, caller: str, change: str,
) -> None:
    repo, files = production_source
    controls = {"CMakeLists.txt": b"# build control\n", "pyproject.toml": b"# package control\n"}
    if change in {"missing-cmake", "missing-both"}:
        del controls["CMakeLists.txt"]
    if change in {"missing-pyproject", "missing-both"}:
        del controls["pyproject.toml"]
    for name, data in controls.items():
        (repo / name).write_bytes(data)
    if controls:
        subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
        subprocess.run([
            "git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "-qm", "tracked source controls",
        ], check=True)
    source_archive = tmp_path / "source.tar.gz"
    # The missing-control cases match the selected tree exactly. Neither the
    # neutral inventory nor a discrepancy intersection can prove Git existence.
    with tarfile.open(source_archive, "w:gz") as archive:
        tracked = subprocess.check_output([
            "git", "-C", str(repo), "ls-tree", "-r", "--name-only", "HEAD",
        ], text=True).splitlines()
        members = {name: (repo / name).read_bytes() for name in tracked if name != "repository-only.txt"}
        members["PKG-INFO"] = b"Name: sample\n"
        if change == "changed-control":
            members["CMakeLists.txt"] += b"# altered\n"
        elif change == "omitted-control":
            del members["pyproject.toml"]
        elif change == "changed-bytes":
            members["python/scenario/reader.py"] += b"# altered\n"
        elif change == "addition":
            members["untracked.txt"] = b"extra\n"
        for name, data in members.items():
            member = tarfile.TarInfo(f"sample-1/{name}")
            member.size = len(data)
            member.mode = 0o755 if change == "changed-mode" and name == "python/scenario/reader.py" else 0o644
            archive.addfile(member, io.BytesIO(data))
    wheel = _wheel(tmp_path / "production.whl", files)

    def verify() -> None:
        if caller == "repository-probe":
            monkeypatch.setattr(repository_only_sdist_probe, "REPOSITORY_ONLY_RESOURCES", ("repository-only.txt",))
            monkeypatch.setattr(sys, "argv", ["probe", str(source_archive), "--root", str(repo)])
            assert repository_only_sdist_probe.main() == 0
        elif caller == "source-stage":
            extract_verified_source(repo, source_archive, tmp_path / "extracted", "HEAD", ("repository-only.txt",))
        else:
            selected = hashlib.sha256(source_archive.read_bytes()).hexdigest()
            result = verify_production_wheel(
                repo, wheel, "HEAD", ("repository-only.txt",), source_archive, expected_archive_sha256=selected,
            )
            assert result["source_archive_sha256"] == selected
            assert result["source_archive_producer_pin_verified"] is True
            # Same Git bytes and controls, but not the compressed input that was extracted.
            original = source_archive.read_bytes()
            source_archive.write_bytes(gzip.compress(gzip.decompress(original), mtime=1))
            unpinned = verify_production_wheel(repo, wheel, "HEAD", ("repository-only.txt",), source_archive)
            assert unpinned["source_archive_producer_pin_verified"] is False
            assert unpinned["source_archive_sha256"] != selected
            with pytest.raises(ValueError, match="SHA-256 differs"):
                verify_production_wheel(
                    repo, wheel, "HEAD", ("repository-only.txt",), source_archive, expected_archive_sha256=selected,
                )
            with pytest.raises(ValueError, match="source archive required"):
                verify_production_wheel(repo, wheel, "HEAD", ("repository-only.txt",), expected_archive_sha256=selected)

    if change == "none":
        verify()
    else:
        reason = "exact scoped Git bytes/modes"
        if change.startswith("missing-"):
            reason = "expected a tracked source file"
        elif change in {"changed-control", "omitted-control"}:
            reason = "required source controls are absent or altered"
        elif change == "addition":
            reason = "archive additions must be exactly"
        with pytest.raises(ValueError, match=reason):
            verify()
        assert not (tmp_path / "extracted").exists()


def test_installed_catalog_checks_bytes_without_interpreting_source_references(tmp_path: Path) -> None:
    repo, installed = tmp_path / "source", tmp_path / "installed"
    member = "examples/config/database/sample.json"
    raw = b'{"name":"sample","_provenance":{"sources":["p5-sample","C:/author/notes.md"]}}'
    for root in (repo, installed):
        (root / member).parent.mkdir(parents=True)
        (root / member).write_bytes(raw)
    with zipfile.ZipFile(_wheel(tmp_path / "sample.whl", {member: raw})) as archive:
        _verify_installed_catalog(archive, repo, installed)
        for root in (repo, installed):
            (root / member).write_bytes(b"{}")
            with pytest.raises(AssertionError, match="sample.json"):
                _verify_installed_catalog(archive, repo, installed)
            (root / member).write_bytes(raw)


def test_linux_maps_parser_preserves_spaces_and_exact_backend_name(tmp_path: Path) -> None:
    expected = tmp_path / "installed package/lib/libef_facade_backend.so"
    other = tmp_path / "other package/libef_facade_backend.so"
    maps = "\n".join([
        f"1000-2000 r--p 00000000 08:01 123 {expected}",
        f"2000-3000 r-xp 00001000 08:01 123 {expected}",
        f"3000-4000 r--p 00000000 08:01 124 {expected}.backup",
        "4000-5000 rw-p 00000000 00:00 0",
        "5000-6000 rw-p 00000000 00:00 0 [heap]",
    ])
    assert _linux_backend_paths(maps) == {expected.resolve()}
    both = _linux_backend_paths(maps + f"\n6000-7000 r-xp 00000000 08:01 125 {other}")
    assert both == {expected.resolve(), other.resolve()}
    assert both != {expected.resolve()}
    with pytest.raises(ValueError, match="loaded backend mapping is deleted"):
        _linux_backend_paths(maps + f"\n7000-8000 r-xp 00000000 08:01 126 {expected} (deleted)")


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="requires actual Linux /proc mappings")
def test_actual_loaded_backend_in_directory_with_spaces(tmp_path: Path) -> None:
    compiler = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if compiler is None:
        pytest.skip("shared-library regression requires a C compiler")
    directory = tmp_path / "outside checkout installation with spaces/lib"
    directory.mkdir(parents=True)
    source = directory / "probe.c"
    source.write_text("int backend_probe(void) { return 42; }\n", encoding="utf-8")
    backend = directory / "libef_facade_backend.so"
    subprocess.run([compiler, "-shared", "-fPIC", str(source), "-o", str(backend)], check=True)
    decoy = directory / "libef_facade_backend.so.backup"
    shutil.copyfile(backend, decoy)
    consumer = Path(repository_only_sdist_probe.__file__).parents[1] / "composition/authoring_owner_consumer.py"
    # A child keeps these test libraries out of the pytest process's own maps.
    subprocess.run([sys.executable, "-I", "-c", """
import ctypes
from pathlib import Path
import runpy
import sys
backend, decoy, consumer = map(Path, sys.argv[1:])
loaded = ctypes.CDLL(str(backend))
other = ctypes.CDLL(str(decoy))
assert loaded.backend_probe() == other.backend_probe() == 42
paths = runpy.run_path(str(consumer))["_linux_backend_paths"](Path("/proc/self/maps").read_text())
assert paths == {backend.resolve()}, paths
print("actual loaded backend pathname with spaces verified:", backend)
    """, str(backend), str(decoy), str(consumer)], check=True)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="requires actual Linux /proc mappings")
def test_deleted_loaded_backend_mapping_fails_closed(tmp_path: Path) -> None:
    compiler = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if compiler is None:
        pytest.skip("shared-library regression requires a C compiler")
    first_dir = tmp_path / "first installation with spaces/lib"
    second_dir = tmp_path / "second installation with spaces/lib"
    first_dir.mkdir(parents=True)
    second_dir.mkdir(parents=True)
    source = first_dir / "probe.c"
    source.write_text("int backend_probe(void) { return 43; }\n", encoding="utf-8")
    first = first_dir / "libef_facade_backend.so"
    second = second_dir / "libef_facade_backend.so"
    subprocess.run([compiler, "-shared", "-fPIC", str(source), "-o", str(first)], check=True)
    shutil.copyfile(first, second)
    consumer = Path(repository_only_sdist_probe.__file__).parents[1] / "composition/authoring_owner_consumer.py"
    # Keep both mappings and the unlink operation in a child process so the
    # pytest process cannot accidentally satisfy the installed-origin check.
    subprocess.run([sys.executable, "-I", "-c", """
import ctypes
from pathlib import Path
import runpy
import sys
first, second, consumer = map(Path, sys.argv[1:])
loaded_first = ctypes.CDLL(str(first))
loaded_second = ctypes.CDLL(str(second))
assert loaded_first.backend_probe() == loaded_second.backend_probe() == 43
second.unlink()
parser = runpy.run_path(str(consumer))["_linux_backend_paths"]
try:
    parser(Path("/proc/self/maps").read_text())
except ValueError as exc:
    assert "deleted" in str(exc), exc
else:
    raise AssertionError("deleted backend mapping was silently omitted")
""", str(first), str(second), str(consumer)], check=True)
