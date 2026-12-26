from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from tests.architecture.build_system.repository_only_sdist_probe import verify_scope
from tests.architecture.build_system import sdist_wheel_stage
from tests.architecture.build_system.sdist_wheel_stage import extract_verified_source
from tools.architecture.source_distribution_inventory import compare_source_distribution, main


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    root = tmp_path / "checkout"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "config", "core.autocrlf", "false"], check=True)
    (root / "README.md").write_bytes(b"unit example\n")
    (root / "sample.txt").write_bytes(b"archived sample\n")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "sample",
        ],
        check=True,
    )
    return root


def _archive(path: Path, members: list[tuple[str, bytes, int]]) -> Path:
    with tarfile.open(path, "w:gz") as source:
        for name, content, mode in members:
            info = tarfile.TarInfo(name)
            info.size = len(content)
            info.mode = mode
            source.addfile(info, io.BytesIO(content))
    return path


def test_matches_git_objects_not_working_tree(checkout: Path, tmp_path: Path) -> None:
    archive = _archive(
        tmp_path / "sample.tar.gz",
        [
            ("sample-1/README.md", b"unit example\n", 0o644),
            ("sample-1/sample.txt", b"archived sample\n", 0o644),
            ("sample-1/PKG-INFO", b"metadata\n", 0o644),
        ],
    )
    # Source identity is pinned even if the caller has unrelated local edits.
    (checkout / "README.md").write_bytes(b"changed local worktree\n")
    report = compare_source_distribution(checkout, archive)
    assert report["included_tracked_count"] == 2
    assert report["missing_tracked"] == []
    assert report["additional_archive_files"] == ["PKG-INFO"]
    assert report["changed_tracked_bytes"] == []
    assert report["changed_executable_mode"] == []
    assert report["archive_sha256"] == hashlib.sha256(archive.read_bytes()).hexdigest()


def test_omission_change_and_mode_are_distinct(checkout: Path, tmp_path: Path) -> None:
    archive = _archive(
        tmp_path / "sample.tar.gz",
        [("sample-1/README.md", b"different\n", 0o755), ("sample-1/extra.txt", b"extra\n", 0o644)],
    )
    report = compare_source_distribution(checkout, archive)
    assert report["missing_tracked"] == ["sample.txt"]
    assert report["additional_archive_files"] == ["extra.txt"]
    assert report["changed_tracked_bytes"] == ["README.md"]
    assert report["changed_executable_mode"] == ["README.md"]


@pytest.mark.parametrize(
    "mode,changed", [(0o755, False), (0o744, False), (0o641, True), (0o650, True), (0o644, True)],
)
def test_tracked_executable_requires_archive_owner_execution(
    checkout: Path, tmp_path: Path, mode: int, changed: bool,
) -> None:
    # Set the Git index mode explicitly: Windows need not implement POSIX chmod.
    subprocess.run(["git", "-C", str(checkout), "update-index", "--chmod=+x", "README.md"], check=True)
    subprocess.run([
        "git", "-C", str(checkout), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-qm", "executable source",
    ], check=True)
    archive = _archive(tmp_path / "sample.tar.gz", [
        ("sample-1/README.md", b"unit example\n", mode),
        ("sample-1/sample.txt", b"archived sample\n", 0o644),
    ])
    report = compare_source_distribution(checkout, archive)
    assert report["changed_tracked_bytes"] == []
    assert report["changed_executable_mode"] == (["README.md"] if changed else [])


def test_omission_not_reported_as_complete(
    checkout: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    archive = _archive(
        tmp_path / "sample.tar.gz",
        [("sample-1/README.md", b"unit example\n", 0o644)],
    )
    monkeypatch.setattr(sys, "argv", ["inventory", str(archive), "--root", str(checkout)])
    assert main() == 1
    assert json.loads(capsys.readouterr().out)["missing_tracked"] == ["sample.txt"]


@pytest.mark.parametrize(
    ("names", "reason"),
    [
        (["sample-1/../outside"], "invalid archive path"),
        (["/sample-1/file"], "invalid archive path"),
        (["sample-1/file", "sample-1/file"], "duplicate archive member"),
        (["sample-1/file", "sample-2/file"], "multiple top-level directories"),
        (["sample-1/file", "sample-1/file/nested"], "file used as directory"),
        (["sample-1/file/nested", "sample-1/file"], "file used as directory"),
        (["sample-1"], "unsupported archive member"),
        ([], "contains no regular files"),
    ],
)
def test_invalid_archive_is_not_an_inventory(
    checkout: Path, tmp_path: Path, names: list[str], reason: str
) -> None:
    archive = _archive(tmp_path / "sample.tar.gz", [(name, b"sample", 0o644) for name in names])
    with pytest.raises(ValueError, match=reason):
        compare_source_distribution(checkout, archive)


def test_nonregular_member_is_not_treated_as_bytes(checkout: Path, tmp_path: Path) -> None:
    archive = tmp_path / "sample.tar.gz"
    with tarfile.open(archive, "w:gz") as source:
        info = tarfile.TarInfo("sample-1/link")
        info.type = tarfile.SYMTYPE
        info.linkname = "README.md"
        source.addfile(info)
    with pytest.raises(ValueError, match="unsupported archive member"):
        compare_source_distribution(checkout, archive)



def test_repository_only_scope_requires_a_tracked_omission(
    checkout: Path, tmp_path: Path,
) -> None:
    archive = _archive(
        tmp_path / "sample.tar.gz",
        [("sample-1/README.md", b"unit example\n", 0o644)],
    )
    report = compare_source_distribution(checkout, archive)
    verify_scope(report, ("sample.txt",), ("README.md",))
    with pytest.raises(ValueError, match="repository-only paths must be tracked and absent"):
        verify_scope(report, ("unknown.txt",))
    with pytest.raises(ValueError, match="repository-only paths must be tracked and absent"):
        verify_scope(report, ("README.md",))
    assert report["missing_tracked"] == ["sample.txt"]


def test_repository_only_scope_does_not_excuse_lost_positive_control(
    checkout: Path, tmp_path: Path,
) -> None:
    archive = _archive(
        tmp_path / "sample.tar.gz",
        [("sample-1/extra.txt", b"untracked sample\n", 0o644)],
    )
    report = compare_source_distribution(checkout, archive)
    with pytest.raises(ValueError, match="required source controls are absent or altered"):
        verify_scope(report, ("sample.txt",), ("README.md",))


def test_repository_only_scope_does_not_excuse_changed_positive_control(
    checkout: Path, tmp_path: Path,
) -> None:
    archive = _archive(
        tmp_path / "sample.tar.gz",
        [("sample-1/README.md", b"changed\n", 0o644)],
    )
    report = compare_source_distribution(checkout, archive)
    with pytest.raises(ValueError, match="required source controls are absent or altered"):
        verify_scope(report, ("sample.txt",), ("README.md",))



def test_repository_only_scope_rejects_unadjudicated_omission(
    checkout: Path, tmp_path: Path,
) -> None:
    archive = _archive(
        tmp_path / "sample.tar.gz",
        [("sample-1/PKG-INFO", b"metadata\n", 0o644)],
    )
    report = compare_source_distribution(checkout, archive)
    with pytest.raises(ValueError, match="unadjudicated tracked archive omissions"):
        verify_scope(report, ("sample.txt",))


@pytest.fixture
def strict_checkout(checkout: Path) -> Path:
    (checkout / "CMakeLists.txt").write_bytes(b"# build control\n")
    (checkout / "pyproject.toml").write_bytes(b"# package control\n")
    subprocess.run(["git", "-C", str(checkout), "add", "."], check=True)
    subprocess.run([
        "git", "-C", str(checkout), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-qm", "tracked build controls",
    ], check=True)
    return checkout


def _strict_archive(path: Path, readme: bytes, mode: int = 0o644) -> Path:
    return _archive(path, [
        ("sample-1/README.md", readme, mode),
        ("sample-1/CMakeLists.txt", b"# build control\n", 0o644),
        ("sample-1/pyproject.toml", b"# package control\n", 0o644),
        ("sample-1/PKG-INFO", b"Name: sample\n", 0o644),
    ])


def test_verified_stage_extracts_exact_git_bytes_and_preserves_scoped_omission(
    strict_checkout: Path, tmp_path: Path,
) -> None:
    archive = _strict_archive(tmp_path / "source.tar.gz", b"unit example\n")
    source, inventory = extract_verified_source(
        strict_checkout, archive, tmp_path / "extracted", "HEAD", ("sample.txt",),
    )
    assert source.name == "sample-1"
    assert (source / "README.md").read_bytes() == b"unit example\n"
    assert not (source / "sample.txt").exists()
    assert not (source / ".git").exists()
    assert inventory["missing_tracked"] == ["sample.txt"]


def test_source_stage_rejects_changed_source_before_extracting(
    strict_checkout: Path, tmp_path: Path,
) -> None:
    archive = _strict_archive(tmp_path / "source.tar.gz", b"changed")
    destination = tmp_path / "extracted"
    with pytest.raises(ValueError, match="exact scoped Git bytes"):
        extract_verified_source(strict_checkout, archive, destination, "HEAD", ("sample.txt",))
    assert not destination.exists()


def test_source_stage_rejects_executable_mode_drift_before_extracting(
    strict_checkout: Path, tmp_path: Path,
) -> None:
    archive = _strict_archive(tmp_path / "source.tar.gz", b"unit example\n", 0o755)
    destination = tmp_path / "extracted"
    with pytest.raises(ValueError, match="exact scoped Git bytes/modes"):
        extract_verified_source(strict_checkout, archive, destination, "HEAD", ("sample.txt",))
    assert not destination.exists()


@pytest.mark.parametrize("changed_field", [
    None, "revision", "tree", "sha256", "null", "empty", "short", "uppercase", "nonhex", "number", "missing",
])
def test_source_stage_checks_same_revision_archive_handoff(
    strict_checkout: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    changed_field: str | None,
) -> None:
    checkout = strict_checkout
    archive = _strict_archive(tmp_path / "source.tar.gz", b"unit example\n")
    archive_bytes = archive.read_bytes()
    producer = {
        "revision": subprocess.check_output(
            ["git", "-C", str(checkout), "rev-parse", "HEAD"], text=True,
        ).strip(),
        "tree": subprocess.check_output(
            ["git", "-C", str(checkout), "rev-parse", "HEAD^{tree}"], text=True,
        ).strip(),
        "inventory": {"archive_sha256": hashlib.sha256(archive_bytes).hexdigest()},
    }
    if changed_field == "sha256":
        producer["inventory"]["archive_sha256"] = "0" * 64
    elif changed_field in {"revision", "tree"}:
        producer[changed_field] = "0" * 40
    elif changed_field == "missing":
        del producer["inventory"]["archive_sha256"]
    elif changed_field is not None:
        producer["inventory"]["archive_sha256"] = {
            "null": None, "empty": "", "short": "a" * 63,
            "uppercase": "A" * 64, "nonhex": "g" * 64, "number": 123,
        }[changed_field]
    producer_path = tmp_path / "producer.json"
    producer_path.write_text(json.dumps(producer), encoding="utf-8")
    receipt = tmp_path / "consumer.json"
    stage = tmp_path / "stage"
    monkeypatch.setattr(sdist_wheel_stage, "REPOSITORY_ONLY_RESOURCES", ("sample.txt",))
    monkeypatch.setattr(sys, "argv", [
        "stage", "--root", str(checkout), "--stage", str(stage), "--receipt", str(receipt),
        "--source-archive", str(archive), "--source-receipt", str(producer_path),
    ])
    if changed_field is None:
        assert sdist_wheel_stage.main() == 0
        result = json.loads(receipt.read_text(encoding="utf-8"))
        assert result["source_archive_origin"] == "verified-handoff"
        assert result["inventory"] == compare_source_distribution(checkout, archive)
        assert (Path(result["source_root"]) / "README.md").read_bytes() == b"unit example\n"
        assert not (stage / "archive").exists()
    else:
        message = "canonical 64-hex SHA-256"
        if changed_field == "sha256":
            message = "SHA-256 differs"
        elif changed_field in {"revision", "tree"}:
            message = "same Git revision/tree"
        with pytest.raises(ValueError, match=message):
            sdist_wheel_stage.main()
        assert not receipt.exists()
        assert not (stage / "extracted").exists()
    assert archive.read_bytes() == archive_bytes


def _commit_fixture(root: Path, message: str) -> None:
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    subprocess.run([
        "git", "-C", str(root), "-c", "user.name=Test", "-c",
        "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
        "commit", "-qm", message,
    ], check=True)


@pytest.fixture
def backend_checkout(strict_checkout: Path) -> Path:
    root = strict_checkout
    (root / "pyproject.toml").write_text(
        '[build-system]\nrequires=["scikit-build-core"]\n'
        'build-backend="scikit_build_core.build"\n'
        '[project]\nname="scope_probe"\nversion="0.1.0"\n'
        '[tool.scikit-build]\nsdist.exclude=["/sample.txt"]\n', encoding="utf-8",
    )
    (root / ".gitignore").write_text("build-*/\n_deps/\n!docs/\n", encoding="utf-8")
    (root / ".gitattributes").write_text("docs/owned.md text eol=crlf\n", encoding="utf-8")
    (root / "docs").mkdir()
    (root / "docs/owned.md").write_bytes(b"genuine tracked docs\n")
    (root / "script.sh").write_bytes(b"#!/bin/sh\ntrue\n")
    _commit_fixture(root, "real backend controls")
    # The canonical production backend is Linux. Record executable mode there;
    # Windows consumes that same verified archive and has separate mode tests.
    if sys.platform != "win32":
        (root / "script.sh").chmod(0o755)
        _commit_fixture(root, "executable control")
    return root


def _run_producer(root: Path, stage: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    receipt = stage.parent / (stage.name + ".json")
    monkeypatch.setattr(sdist_wheel_stage, "REPOSITORY_ONLY_RESOURCES", ("sample.txt",))
    monkeypatch.setattr(sys, "argv", [
        "stage", "--root", str(root), "--stage", str(stage), "--receipt", str(receipt),
    ])
    assert sdist_wheel_stage.main() == 0
    return json.loads(receipt.read_text(encoding="utf-8"))


@pytest.mark.parametrize("reverse", [False, True])
def test_source_producer_isolates_contaminated_backend_inputs(
    backend_checkout: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reverse: bool,
) -> None:
    # Required in the source-archive CI job, which installs the actual backend.
    # Other source-only pytest invocations need not provision a build backend.
    pytest.importorskip("scikit_build_core")
    root = backend_checkout
    clean = _run_producer(root, tmp_path / "clean-stage", monkeypatch)
    markers = [
        root / build / dep / f"child{j}" / directory / "not-source.md"
        for build in ("build-workshop", "build-alternative")
        for dep in ("_deps", "_deps2", "dependency")
        for j in range(4) for directory in ("a", "b", "docs", "z")
    ]
    markers.extend([root / "untracked.md", root / "docs/untracked.md"])
    for path in reversed(markers) if reverse else markers:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("not part of the selected revision\n", encoding="utf-8")
    subprocess.run([
        "git", "-C", str(root), "check-ignore", "-q", str(markers[0]),
    ], check=True)
    raw = tmp_path / "raw"
    raw.mkdir()
    subprocess.run([
        sys.executable, "-I", "-B", "-c",
        "from scikit_build_core.build import build_sdist; import sys; build_sdist(sys.argv[1])",
        str(raw),
    ], cwd=root, check=True)
    raw_inventory = compare_source_distribution(root, next(raw.glob("*.tar.gz")))
    # Raw backend is not qualified. The untracked root marker is not ignored;
    # the exact ignored leak count depends on backend version and traversal order.
    assert "untracked.md" in raw_inventory["additional_archive_files"]
    dirty = _run_producer(root, tmp_path / "contaminated-stage", monkeypatch)
    for result in (clean, dirty):
        inventory = result["inventory"]
        assert inventory["missing_tracked"] == ["sample.txt"]
        assert inventory["additional_archive_files"] == ["PKG-INFO"]
        assert inventory["changed_tracked_bytes"] == []
        assert inventory["changed_executable_mode"] == []
        extracted = Path(result["source_root"])
        assert (extracted / "docs/owned.md").read_bytes() == b"genuine tracked docs\n"
        assert not (extracted / "docs/untracked.md").exists()
        assert not (extracted / "untracked.md").exists()
        assert not (extracted / "build-workshop").exists()
    assert clean["revision"] == dirty["revision"]
    assert clean["tree"] == dirty["tree"]
    for field in clean["inventory"].keys() - {"archive_sha256"}:
        assert clean["inventory"][field] == dirty["inventory"][field]
    assert all(path.exists() for path in markers)
    assert not list((tmp_path / "contaminated-stage").glob("source-input-*"))


@pytest.mark.parametrize("change", ["modified", "staged", "deleted", "added", "staged_then_reverted", "mode_only"])
def test_source_producer_rejects_tracked_changes(
    backend_checkout: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str,
) -> None:
    root = backend_checkout
    path = root / "README.md"
    if change == "mode_only":
        subprocess.run(["git", "-C", str(root), "update-index", "--chmod=+x", "README.md"], check=True)
        assert path.read_bytes() == b"unit example\n"
    elif change == "deleted":
        path.unlink()
    elif change == "added":
        path = root / "new-tracked.txt"
        path.write_text("new content\n", encoding="utf-8")
    else:
        path.write_text("modified\n", encoding="utf-8")
    if change in {"staged", "added", "staged_then_reverted"}:
        subprocess.run(["git", "-C", str(root), "add", str(path)], check=True)
    if change == "staged_then_reverted":
        path.write_bytes(b"unit example\n")
    stage = tmp_path / "must-not-stage"
    with pytest.raises(ValueError, match="clean tracked Git tree"):
        _run_producer(root, stage, monkeypatch)
    assert not stage.exists()


def test_source_producer_uses_git_lf_blob_despite_actual_crlf_checkout(
    backend_checkout: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("scikit_build_core")
    root = backend_checkout
    # Force a real attribute-driven checkout, not a nominal eol=crlf
    # attribute on a file that has only ever been written with LF.
    path = root / "docs/owned.md"
    path.unlink()
    subprocess.run(["git", "-C", str(root), "checkout-index", "--force", "--index", "docs/owned.md"], check=True)
    assert path.read_bytes() == b"genuine tracked docs\r\n"
    blob = subprocess.check_output(["git", "-C", str(root), "show", "HEAD:docs/owned.md"])
    assert blob == b"genuine tracked docs\n"
    assert not subprocess.check_output([
        "git", "-C", str(root), "status", "--porcelain=v1", "--untracked-files=no",
    ])
    result = _run_producer(root, tmp_path / "crlf-stage", monkeypatch)
    assert (Path(result["source_root"]) / "docs/owned.md").read_bytes() == blob
    assert result["inventory"]["changed_tracked_bytes"] == []
    assert result["inventory"]["changed_executable_mode"] == []
    assert path.read_bytes() == b"genuine tracked docs\r\n"


def test_source_stage_case_distinct_git_paths_do_not_silently_alias(
    strict_checkout: Path, tmp_path: Path, record_property,
) -> None:
    # Git objects can contain both names, even when the destination filesystem
    # is case-insensitive. Build the neutral tree through the index so the
    # test itself does not depend on whether the checkout can represent them.
    root = strict_checkout
    labels = {"Case.txt": b"first exact blob\n", "case.txt": b"second exact blob\n"}
    for label, contents in labels.items():
        oid = subprocess.check_output(
            ["git", "-C", str(root), "hash-object", "-w", "--stdin"], input=contents,
        ).decode("ascii").strip()
        subprocess.run([
            "git", "-C", str(root), "-c", "core.ignorecase=false", "update-index",
            "--add", "--cacheinfo", f"100644,{oid},{label}",
        ], check=True)
    subprocess.run([
        "git", "-C", str(root), "-c", "user.name=Test", "-c",
        "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
        "commit", "-qm", "case-distinct source identities",
    ], check=True)
    archive = _archive(tmp_path / "case-distinct.tar.gz", [
        ("sample-1/README.md", b"unit example\n", 0o644),
        ("sample-1/CMakeLists.txt", b"# build control\n", 0o644),
        ("sample-1/pyproject.toml", b"# package control\n", 0o644),
        ("sample-1/PKG-INFO", b"Name: sample\n", 0o644),
        *((f"sample-1/{label}", contents, 0o644) for label, contents in labels.items()),
    ])
    case_probe = tmp_path / "CaseSensitivityProbe"
    case_probe.touch()
    case_insensitive = (tmp_path / "casesensitivityprobe").exists()
    record_property("case_insensitive_destination", str(case_insensitive).lower())
    destination = tmp_path / "case-stage"
    if case_insensitive:
        # Collision is detectable on the real Windows destination and must
        # fail closed, preserving the first member instead of replacing it.
        with pytest.raises(FileExistsError):
            extract_verified_source(root, archive, destination, "HEAD", ("sample.txt",))
        assert (destination / "sample-1" / "Case.txt").read_bytes() == labels["Case.txt"]
    else:
        source, inventory = extract_verified_source(root, archive, destination, "HEAD", ("sample.txt",))
        for label, contents in labels.items():
            assert (source / label).read_bytes() == contents
        assert inventory["missing_tracked"] == ["sample.txt"]
        assert inventory["changed_tracked_bytes"] == []


@pytest.mark.parametrize("attribute", ["export-ignore", "export-subst"])
def test_source_producer_preserves_raw_blobs_despite_export_attributes(
    backend_checkout: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, attribute: str,
) -> None:
    pytest.importorskip("scikit_build_core")
    root = backend_checkout
    (root / "README.md").write_bytes(b"$Format:%H$\n")
    (root / ".gitattributes").write_text(f"README.md {attribute}\n", encoding="utf-8")
    _commit_fixture(root, "export alteration")
    result = _run_producer(root, tmp_path / "exact-stage", monkeypatch)
    assert (Path(result["source_root"]) / "README.md").read_bytes() == b"$Format:%H$\n"
    assert result["inventory"]["changed_tracked_bytes"] == []
    assert result["inventory"]["missing_tracked"] == ["sample.txt"]


def test_source_producer_rejects_unsupported_git_objects(
    backend_checkout: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = backend_checkout
    # A gitlink is not a regular Git blob; it may not become a source input.
    head = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    subprocess.run([
        "git", "-C", str(root), "update-index", "--add", "--cacheinfo", f"160000,{head},external",
    ], check=True)
    subprocess.run([
        "git", "-C", str(root), "-c", "user.name=Test", "-c",
        "user.email=test@example.invalid", "-c", "commit.gpgsign=false", "commit", "-qm", "gitlink",
    ], check=True)
    with pytest.raises(ValueError, match="unsupported Git tree entry"):
        sdist_wheel_stage._materialize_revision(root, "HEAD", tmp_path / "snapshot")
    assert not (tmp_path / "snapshot").exists()


def test_source_producer_requires_new_external_stage(
    backend_checkout: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValueError, match="outside the checkout"):
        _run_producer(backend_checkout, backend_checkout / "nested-stage", monkeypatch)
    existing = tmp_path / "existing-stage"
    existing.mkdir()
    with pytest.raises(FileExistsError):
        _run_producer(backend_checkout, existing, monkeypatch)
