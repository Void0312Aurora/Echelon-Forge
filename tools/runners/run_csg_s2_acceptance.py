#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the integrated CSG-S2 acceptance scenario")
    parser.add_argument(
        "--scenario",
        default=os.path.join(REPO_ROOT, "scenarios", "naval", "csg", "csg_s2_unified_acceptance_v1.json"),
    )
    parser.add_argument("--seed", type=int, default=20261240)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    from pathlib import Path
    from python.runtime_bootstrap import ensure_repo_imports

    ensure_repo_imports()
    from python.testing.naval.csg_s2_acceptance import (
        run_csg_s2_acceptance,
        validate_csg_s2_acceptance_artifact,
    )

    scenario_payload = json.loads(Path(args.scenario).read_text(encoding="utf-8"))
    artifact = run_csg_s2_acceptance(args.scenario, seed=args.seed, output_path=args.output)
    ok, failed_checks = validate_csg_s2_acceptance_artifact(artifact, scenario_payload)
    native = artifact.get("native", {})
    print(
        json.dumps(
            {
                "schema": artifact["schema"],
                "scenario": artifact["scenario"],
                "seed": artifact["seed"],
                "cec": native.get("cec", {}),
                "aaw": native.get("aaw", {}),
                "asuw": native.get("asuw", {}),
                "asw": native.get("asw", {}),
                "ew": native.get("ew", {}),
                "carrier_air": native.get("carrier_air", {}),
                "commander": native.get("commander", {}),
                "authority_chain": native.get("authority_chain", {}),
                "commander_rl": artifact.get("commander_rl", {}),
                "engagement_events": native.get("engagement_events", {}),
                "replay": artifact.get("replay", {}),
                "verification": {
                    **artifact.get("verification", {}),
                    "passed": ok,
                    "failed_checks": failed_checks,
                },
            },
            sort_keys=True,
        )
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
