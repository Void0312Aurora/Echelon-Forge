"""Diagnostic-only native stack sampling. Not a Coverage qualification gate.

Run the exact existing CTest selection without changing build flags, tests,
timeout or environment. Sample the aggregate test process separately; debugger
attachment can perturb wall time, so only the unprofiled runs qualify Coverage.
"""
from __future__ import annotations

from collections.abc import Iterable
import contextlib
import json
import os
from pathlib import Path
import signal
import subprocess
from time import monotonic, sleep

from tools.runners import ci_coverage_runtime_evidence as resources
from tools.runners import ci_coverage_sharding as sharding


def find_child(parent: int, executable: Path, proc: Path = Path("/proc")) -> int | None:
    children = resources.optional_text(proc / str(parent) / "task" / str(parent) / "children")
    for child in (children or "").split():
        if not child.isdecimal():
            continue
        try:
            actual = (proc / child / "exe").resolve(strict=True)
        except OSError:
            continue
        if actual == executable:
            return int(child)
    return None


def thread_ticks(pid: int, proc: Path = Path("/proc")) -> dict[str, list[int]]:
    values = {}
    for path in (proc / str(pid) / "task").glob("*/stat"):
        raw = resources.optional_text(path)
        if raw is None:
            continue
        # Fields after the final ')' begin with state (field 3). Keep exact
        # per-thread user/system ticks to identify CPU-active vs idle stacks.
        fields = raw.rpartition(")")[2].split()
        if len(fields) >= 13:
            values[path.parent.name] = [int(fields[11]), int(fields[12])]
    return values


def capture(pid: int, output: Path) -> bool:
    # The workload itself remains unprivileged. Disable untrusted debugger
    # initialization, target auto-loading and network debug-info retrieval.
    command = [
        "sudo", "-n", "/usr/bin/gdb", "--nx", "--nh", "--batch",
        "-iex", "set auto-load off", "-iex", "set debuginfod enabled off",
        "-ex", "set pagination off", "-p", str(pid),
        "-ex", "thread apply all bt 24", "-ex", "detach",
    ]
    try:
        with output.open("wb") as log:
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT,
                                    timeout=25, check=False)
    except subprocess.TimeoutExpired:
        return False
    return result.returncode == 0 and "#0 " in output.read_text(errors="replace")


def wait_for_samples(process: subprocess.Popen, executable: Path, output: Path,
                     *, intervals: Iterable[int] = (17, 31, 43, 29)) -> list[dict]:
    start = monotonic()
    samples = []
    intervals = tuple(intervals)
    next_sample = start + intervals[0]
    while process.poll() is None:
        if monotonic() < next_sample:
            sleep(max(0, min(1, next_sample - monotonic())))
            continue
        pid = find_child(process.pid, executable)
        if pid is None:
            next_sample = monotonic() + 1
            continue
        stamp = monotonic()
        index = len(samples)
        path = output / f"stack-{index:03d}.txt"
        before = thread_ticks(pid)
        ok = capture(pid, path)
        samples.append({"elapsed_seconds": stamp - start, "pid": pid,
                        "thread_cpu_ticks": before, "stack": path.name,
                        "stack_captured": ok, "capture_wall_seconds": monotonic() - stamp})
        resources.write_evidence(output / "samples.json", {"samples": samples})
        next_sample = monotonic() + intervals[(index + 1) % len(intervals)]
    return samples


def main() -> int:
    build = Path("build-coverage").resolve()
    output = Path("coverage-cpu-probe").resolve()
    output.mkdir(exist_ok=False)
    suites = sharding.configured_suites(build, output)
    suite = next(s for s in suites if s.name == "ef_test_all")
    command = ["ctest", "--test-dir", str(build), "-L", "nightly", "-R",
               sharding.SELECTOR, "--output-on-failure", "--no-tests=error"]
    sharding.write_json(output / "environment.json", sharding.tool_evidence(build))
    sharding.write_json(output / "command.json", {"command": command,
                        "configured_timeout": suite.timeout_seconds, "diagnostic_only": True})
    with resources.measure(output / "runtime.json") as evidence, (output / "ctest.log").open("wb") as log:
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                   start_new_session=True)
        try:
            samples = wait_for_samples(process, Path(suite.command[0]).resolve(), output)
            status = process.wait()
        finally:
            if process.poll() is None:
                # A diagnostic failure must not orphan the actual test process.
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=10)
        evidence["returncode"] = status
    usable = sum(sample["stack_captured"] for sample in samples)
    sharding.write_json(output / "result.json", {"diagnostic_only": True, "ctest_returncode": status,
                        "samples": len(samples), "usable_samples": usable})
    print(json.dumps({"ctest_returncode": status, "usable_samples": usable}), flush=True)
    # Preserve actual CTest failures; a timed-out diagnostic can still provide
    # useful partial profiles but cannot be reported as qualification success.
    return status if status else (0 if usable >= 5 else 1)


if __name__ == "__main__":
    raise SystemExit(main())
