"""Source-only checks for reference-physics benchmark diagnostics and discovery."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

import pytest

from tools.benchmarks import benchmark_reference_physics as benchmark


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )


@pytest.fixture
def git_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if shutil.which("git") is None:
        pytest.skip("requires git")
    _git(tmp_path, "init", "--quiet")
    _git(tmp_path, "config", "core.autocrlf", "false")
    (tmp_path / "source.txt").write_bytes(b"initial\n")
    (tmp_path / ".gitignore").write_bytes(b"ignored/\n")
    _git(tmp_path, "add", "source.txt", ".gitignore")
    _git(
        tmp_path,
        "-c", "user.name=Benchmark Test",
        "-c", "user.email=benchmark@example.invalid",
        "-c", "commit.gpgsign=false",
        "commit", "--quiet", "-m", "fixture",
    )
    monkeypatch.setattr(benchmark, "ROOT", tmp_path)
    return tmp_path


def test_git_worktree_status_clean_ignores_ignored_files(git_repo: Path) -> None:
    assert benchmark.git_revision()
    assert benchmark.git_worktree_status() == "clean"
    (git_repo / "ignored").mkdir()
    (git_repo / "ignored" / "build.bin").write_bytes(b"not tracked")

    assert benchmark.git_worktree_status() == "clean"


@pytest.mark.parametrize("change", ["tracked", "staged", "untracked"])
def test_git_worktree_status_dirty(git_repo: Path, change: str) -> None:
    revision = benchmark.git_revision()
    assert revision
    assert benchmark.git_worktree_status() == "clean"
    path = git_repo / ("new.txt" if change == "untracked" else "source.txt")
    path.write_bytes(b"changed\n")
    if change == "staged":
        _git(git_repo, "add", "source.txt")

    assert benchmark.git_revision() == revision
    assert benchmark.git_worktree_status() == "dirty"


def test_git_failure_is_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    def failed_git(command: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(command, 128)

    monkeypatch.setattr(benchmark.subprocess, "run", failed_git)

    assert benchmark.git_revision() is None
    assert benchmark.git_worktree_status() == "unknown"


def test_missing_git_is_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing_git(*args: object, **kwargs: object) -> None:
        raise FileNotFoundError("git")

    monkeypatch.setattr(benchmark.subprocess, "run", missing_git)

    assert benchmark.git_revision() is None
    assert benchmark.git_worktree_status() == "unknown"


@pytest.mark.parametrize("option", ["--help", "--list-cases"])
def test_cli_discovery_is_source_only(
    option: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def unexpected_runtime() -> None:
        pytest.fail("CLI discovery must not load the native runtime")

    monkeypatch.setattr(benchmark, "load_runtime", unexpected_runtime)

    if option == "--help":
        with pytest.raises(SystemExit) as exit_info:
            benchmark.main([option])
        assert exit_info.value.code == 0
        assert "--list-cases" in capsys.readouterr().out
    else:
        assert benchmark.main([option]) == 0
        assert capsys.readouterr().out.splitlines() == list(benchmark.CASES)
