"""Run the retained registry/owner selection in one interpreter.

Pytest's successful exit alone does not detect nanobind reference diagnostics
emitted during interpreter shutdown. Keep uncaptured test output, preserve the
complete child stdout/stderr in the CI log, and treat a diagnostic as failure.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys


REPO_ROOT = Path(__file__).resolve().parents[3]

# Keep the registry/owner selections together: independent runs previously
# completed cleanly while the combined sequence exposed the binding lifetime
# violation. The list covers the maintained consumers and the lazy-binding
# regression, not a generic repository-wide test manifest.
REGISTRY_TEST_FILES = (
    "tests/composition/test_registry_adapters.py",
    "tests/architecture/tasking_contracts/test_decision_registry.py",
    "tests/architecture/tasking_contracts/test_failure_domains.py",
    "tests/architecture/tasking_contracts/test_ground_capability_labels.py",
    "tests/architecture/tasking_contracts/test_ground_scripted_registry.py",
    "tests/architecture/tasking_contracts/test_policy_contract.py",
    "tests/architecture/tasking_contracts/test_scenario_loader_runtime_contract.py",
    "tests/architecture/tasking_contracts/test_tasking_contracts_boundary.py",
    "tests/runtime/simulation/test_facade_batch_backend.py",
    "tests/runtime/bindings/test_lazy_binding_resolution.py",
    "tests/world_batch/test_world_batch_core.py",
    "tests/world_batch/test_world_batch_runtime_surface.py",
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--junit", type=Path, help="write the actual pytest case inventory")
    args = parser.parse_args()
    command = [sys.executable, "-B", "-m", "pytest", "-s", "-q", "-ra"]
    if args.junit is not None:
        command.extend(("--junitxml", str(args.junit.resolve())))
    command.extend(REGISTRY_TEST_FILES)
    env = os.environ.copy()
    # Explicit checkout and interpreter rather than ambient Python search paths.
    for key in ("PYTHONHOME", "PYTHONPATH"):
        env.pop(key, None)
    proc = subprocess.run(
        command,
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    if proc.returncode:
        return proc.returncode
    if "nanobind:" in proc.stderr or "nanobind:" in proc.stdout:
        print("Native binding lifecycle diagnostic in combined registry tests", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
