"""Resource evidence for manually dispatched Coverage qualification.

Measurements are observational: commands retain their arguments, environment,
working directory, exit status and existing timeout owner.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import platform
import subprocess
from time import monotonic

from tools.io_utils import write_json_output

try:
    import resource
except ImportError:  # The Coverage experiment runs on Linux; source tests may not.
    resource = None


def optional_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return None


def cgroup_snapshot(proc: Path, mount: Path) -> dict | None:
    membership = optional_text(proc / "self/cgroup")
    if membership is None:
        return None
    paths = [line.split(":", 2)[2] for line in membership.splitlines()
             if line.startswith("0::")]
    if len(paths) != 1:
        return None
    relative = Path(paths[0].lstrip("/"))
    if ".." in relative.parts:
        return None
    leaf = mount / relative
    files = ("cpu.max", "cpu.stat", "cpuset.cpus.effective", "memory.max",
             "memory.current", "memory.peak", "memory.events")
    # Limits may be imposed by an ancestor. Separate each scope rather
    # than treating a mount-root aggregate as the process's own counters.
    scopes = [leaf, *[parent for parent in leaf.parents
                      if parent == mount or parent.is_relative_to(mount)]]
    return {
        "membership": paths[0],
        "scopes": {scope.relative_to(mount).as_posix(): {
            name: optional_text(scope / name) for name in files
        } for scope in scopes},
    }


def host_snapshot(proc: Path = Path("/proc"), mount: Path = Path("/sys/fs/cgroup")) -> dict:
    cpuinfo = optional_text(proc / "cpuinfo") or ""
    stat = optional_text(proc / "stat") or ""
    return {
        "machine": platform.machine(),
        "cpu_models": sorted({line.partition(":")[2].strip() for line in cpuinfo.splitlines()
                              if line.partition(":")[0].strip() == "model name"}),
        "logical_cpu_count": os.cpu_count(),
        "affinity_cpu_count": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
        "system_cpu_ticks": next((line for line in stat.splitlines() if line.startswith("cpu ")), None),
        "cpu_pressure": optional_text(proc / "pressure/cpu"),
        "cgroup_v2": cgroup_snapshot(proc, mount),
    }


def usage() -> dict | None:
    if resource is None:
        return None
    result = {}
    for name, who in (("self", resource.RUSAGE_SELF), ("children", resource.RUSAGE_CHILDREN)):
        counters = resource.getrusage(who)
        result[name] = {
            "user_seconds": counters.ru_utime,
            "system_seconds": counters.ru_stime,
            # Linux ru_maxrss is KiB. For children this is the largest reaped
            # child, not the simultaneous RSS of the whole process tree.
            "cumulative_max_rss_kib": counters.ru_maxrss if platform.system() == "Linux" else None,
        }
    return result


def write_evidence(path: Path, evidence: dict) -> None:
    # Keep the last valid record if interrupted during a later write.
    temporary = path.with_name(path.name + ".tmp")
    write_json_output(temporary, evidence)
    temporary.replace(path)


@contextmanager
def measure(path: Path):
    """Retain a start record even if the hosted job is killed before completion."""
    evidence = {"status": "running", "host_before": host_snapshot(), "usage_before": usage()}
    write_evidence(path, evidence)
    start = monotonic()
    try:
        yield evidence
    except BaseException:
        evidence["status"] = "failed"
        raise
    else:
        evidence["status"] = "completed"
    finally:
        evidence["wall_seconds"] = monotonic() - start
        evidence["usage_after"] = usage()
        evidence["host_after"] = host_snapshot()
        before, after = evidence["usage_before"], evidence["usage_after"]
        if before is not None and after is not None:
            evidence["cpu_seconds"] = {
                group: {key: after[group][key] - before[group][key]
                        for key in ("user_seconds", "system_seconds")}
                for group in before
            }
        write_evidence(path, evidence)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("a command is required after --")
    with measure(args.output) as evidence:
        completed = subprocess.run(command, check=False)
        evidence["returncode"] = completed.returncode
    return completed.returncode if completed.returncode >= 0 else 128 - completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
