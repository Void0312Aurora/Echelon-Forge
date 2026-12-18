from __future__ import annotations

import base64
import csv
import hashlib
import io
from pathlib import Path
import subprocess
import zipfile

import pytest

from tests.architecture.build_system.wheel_archive_probe import inspect_record, verify_common_source


RECORD = "sample-1.dist-info/RECORD"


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
