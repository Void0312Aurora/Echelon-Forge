"""Synthetic /proc fixtures verify the diagnostic observes only the configured child."""
from pathlib import Path
from unittest.mock import Mock

from tools.runners import ci_coverage_cpu_probe as probe


def test_find_child_checks_actual_executable(tmp_path):
    binary = tmp_path / "test"
    binary.touch()
    other = tmp_path / "other"
    other.touch()
    parent = tmp_path / "proc/42/task/42"
    parent.mkdir(parents=True)
    (parent / "children").write_text("43 44 45")
    for pid, target in [(43, other), (45, binary)]:
        folder = tmp_path / "proc" / str(pid)
        folder.mkdir()
        (folder / "exe").symlink_to(target)
    assert probe.find_child(42, binary, tmp_path / "proc") == 45
    assert probe.find_child(42, tmp_path / "not-present", tmp_path / "proc") is None


def test_thread_ticks_uses_proc_fields_after_comm(tmp_path):
    task = tmp_path / "123/task/456"
    task.mkdir(parents=True)
    fields = ["R", *(["0"] * 10), "123", "45"]
    (task / "stat").write_text(f"456 (name with ) parens) {' '.join(fields)}")
    assert probe.thread_ticks(123, tmp_path) == {"456": [123, 45]}


def test_capture_requires_success_and_stack(tmp_path, monkeypatch):
    stack = tmp_path / "stack.txt"
    seen = []

    def run(command, **kwargs):
        seen.append(command)
        kwargs["stdout"].write(b"#0  fixture_symbol\n")
        return Mock(returncode=0)

    monkeypatch.setattr(probe.subprocess, "run", run)
    assert probe.capture(123, stack)
    assert seen[0][:3] == ["sudo", "-n", "/usr/bin/gdb"]
    assert "set auto-load off" in seen[0]
    assert seen[0][seen[0].index("-p") + 1] == "123"
    assert seen[0][-1] == "detach"


def test_capture_fails_when_debugger_cannot_attach(tmp_path, monkeypatch):
    def run(command, **kwargs):
        kwargs["stdout"].write(b"ptrace denied")
        return Mock(returncode=1)

    monkeypatch.setattr(probe.subprocess, "run", run)
    assert not probe.capture(123, tmp_path / "stack.txt")
