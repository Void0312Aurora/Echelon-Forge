"""Source-only checks for reference-physics benchmark diagnostics and discovery."""

from __future__ import annotations

import subprocess

import pytest

from tools.benchmarks import benchmark_reference_physics as benchmark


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
