#!/usr/bin/env python3

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys


REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from python.testing.suite_manifest import (
    load_contract_suite_manifest,
    resolve_repo_or_abs,
)


def _resolve_repo_or_abs(path: str, repo_root: str) -> str:
    return resolve_repo_or_abs(
        path,
        repo_root,
        empty_message="contract suite path entries must be non-empty",
    )


def _load_suite_specs(path: str, repo_root: str) -> list[str]:
    manifest = load_contract_suite_manifest(path, repo_root)
    return [entry.resolved for entry in manifest.entries]


def main() -> int:
    repo_root = REPO_ROOT
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)

    parser = argparse.ArgumentParser(description="Run JSON-driven scenario contract checks")
    parser.add_argument("--spec", nargs="+", default=[], help="JSON contract files or directories (recursive)")
    parser.add_argument(
        "--suite",
        action="append",
        default=[],
        help="Checked-in JSON suite manifest with a 'specs' list. Repeatable.",
    )
    parser.add_argument("--allow-skips", action="store_true",
                        help="Explicitly allow optional contracts to skip; failures still fail")
    parser.add_argument("--isolation", choices=("same-process", "subprocess"), default="same-process",
                        help="Share process state across selected specs, or run each in a fresh interpreter")
    args = parser.parse_args()

    spec_paths: list[str] = []
    for suite_path in args.suite:
        spec_paths.extend(_load_suite_specs(str(suite_path), repo_root))
    for spec in args.spec:
        path = Path(_resolve_repo_or_abs(spec, repo_root))
        if path.is_dir():
            selected = sorted(path.rglob("*.json"))
            if not selected:
                parser.error(f"contract directory has no JSON specs: {path}")
            spec_paths.extend(str(item) for item in selected)
        else:
            spec_paths.append(str(path))
    # A spec runs once per invocation/process mode, even when selectors overlap.
    spec_paths = list({os.path.normcase(os.path.realpath(path)): os.path.realpath(path)
                       for path in spec_paths}.values())
    if not spec_paths:
        parser.error("at least one --spec or --suite is required")

    missing_specs = [spec_path for spec_path in spec_paths if not os.path.exists(spec_path)]
    if missing_specs:
        print("[contract-runner] stale spec path entries detected:", file=sys.stderr)
        for spec_path in missing_specs:
            print(f"  - {spec_path}", file=sys.stderr)
        return 2

    if args.isolation == "same-process":
        return run_selected_contracts(spec_paths, allow_skips=args.allow_skips)
    for spec_path in spec_paths:
        command = [sys.executable, __file__, "--spec", spec_path]
        if args.allow_skips:
            command.append("--allow-skips")
        result = subprocess.run(command, cwd=repo_root, check=False)
        if result.returncode:
            return int(result.returncode)
    return 0


def run_selected_contracts(spec_paths: list[str], *, allow_skips: bool = False) -> int:
    """Selected assertions are required by default; optional skips need opt-in."""
    from python.testing.contracts import ContractSkipped, run_contract

    passed = failed = skipped = 0
    for spec_path in spec_paths:
        try:
            ok, message = run_contract(spec_path)
        except ContractSkipped as exc:
            print(f"SKIP: {spec_path}: {exc}")
            skipped += 1
            continue
        except Exception as exc:
            ok, message = False, str(exc)
        if ok:
            print(f"PASS: {spec_path}: {message}")
            passed += 1
        else:
            print(f"FAIL: {spec_path}: {message}")
            failed += 1
    print(f"[contract-runner] PASS={passed} FAIL={failed} SKIP={skipped} allow_skips={allow_skips}")
    return 1 if failed or (skipped and not allow_skips) else 0


if __name__ == "__main__":
    raise SystemExit(main())
