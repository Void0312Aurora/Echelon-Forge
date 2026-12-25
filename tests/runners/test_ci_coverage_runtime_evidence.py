"""Coverage diagnostics must preserve execution status and report measured scope."""
import json
from pathlib import Path
import sys

import pytest

from tools.runners import ci_coverage_runtime_evidence as runtime


def test_host_cgroup_evidence_distinguishes_leaf_ancestor_and_missing(tmp_path):
    proc = tmp_path / "proc"
    (proc / "self").mkdir(parents=True)
    (proc / "self/cgroup").write_text("0::/user/job\n", encoding="utf-8")
    (proc / "cpuinfo").write_text("model name : Example CPU\nmodel name : Example CPU\n",
                                  encoding="utf-8")
    (proc / "stat").write_text("cpu 1 2 3 4 5 6 7 8\ncpu0 1 2 3 4 5 6 7 8\n",
                               encoding="utf-8")
    mount = tmp_path / "cgroup"
    leaf = mount / "user/job"
    leaf.mkdir(parents=True)
    (leaf / "cpu.max").write_text("max 100000\n", encoding="utf-8")
    (leaf.parent / "cpu.max").write_text("200000 100000\n", encoding="utf-8")
    (mount / "cpu.stat").write_text("usage_usec 123\n", encoding="utf-8")
    host = runtime.host_snapshot(proc, mount)
    assert host["cpu_models"] == ["Example CPU"]
    assert host["system_cpu_ticks"] == "cpu 1 2 3 4 5 6 7 8"
    assert host["cpu_pressure"] is None
    scopes = host["cgroup_v2"]["scopes"]
    assert scopes["user/job"]["cpu.max"] == "max 100000"
    assert scopes["user"]["cpu.max"] == "200000 100000"
    assert scopes["."]["cpu.stat"] == "usage_usec 123"
    assert scopes["user/job"]["cpu.stat"] is None


@pytest.mark.parametrize("membership", ["1:cpu:/job", "0::/../../outside", ""])
def test_unavailable_cgroup_is_not_misreported_as_root(tmp_path, membership):
    (tmp_path / "self").mkdir()
    (tmp_path / "self/cgroup").write_text(membership, encoding="utf-8")
    assert runtime.cgroup_snapshot(tmp_path, tmp_path / "mount") is None


@pytest.mark.parametrize("code", [0, 7])
def test_runtime_wrapper_preserves_command_cwd_environment_arguments_and_exit(tmp_path, monkeypatch, code):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("COVERAGE_EVIDENCE_TEST_ENV", "unchanged")
    script = (
        "import os, sys, pathlib;"
        "pathlib.Path('observed.txt').write_text(os.environ['COVERAGE_EVIDENCE_TEST_ENV']+':'+sys.argv[1]);"
        "sys.exit(int(sys.argv[2]))"
    )
    path = tmp_path / "evidence/native.json"
    monkeypatch.setattr(sys, "argv", [
        "runtime", "--output", str(path), "--", sys.executable, "-c", script, "literal argument", str(code),
    ])
    assert runtime.main() == code
    assert Path("observed.txt").read_text() == "unchanged:literal argument"
    result = json.loads(path.read_text())
    assert result["status"] == "completed" and result["returncode"] == code
    assert result["wall_seconds"] >= 0
    assert "host_before" in result and "host_after" in result
    if runtime.resource is not None:
        assert result["cpu_seconds"]["children"]["user_seconds"] >= 0
        assert result["cpu_seconds"]["children"]["system_seconds"] >= 0


def test_runtime_phase_failure_retains_start_and_end_and_does_not_swallow_exception(tmp_path):
    path = tmp_path / "phase.json"
    with pytest.raises(RuntimeError, match="control failed"):
        with runtime.measure(path):
            assert json.loads(path.read_text())["status"] == "running"
            raise RuntimeError("control failed")
    result = json.loads(path.read_text())
    assert result["status"] == "failed"
    assert result["wall_seconds"] >= 0
    assert "host_after" in result and "usage_after" in result
