#!/usr/bin/env python3
"""Measure maintained facade construction/setup/normal-step costs, without gates.

Example (set CMO_BUILD_DIR to a clean local build first)::

    python tools/benchmarks/benchmark_reference_physics.py --counts 1,32,256 \
        --steps 200 --warmup 20 --repeats 3 --output reference-cost.json

Each count is entities PER WORLD. Mixed cases alternate room/drag and require
at least two entities. Use --case and one --counts value in a fresh process to
isolate process-wide allocator caches and peak RSS. No raw world, quarantine,
manual exact-stage trace, database, or aircraft/combat fixture is used.

Facility has pre-existing sensor/data-link/health components unlike the bounded
reference body. These are construction/system-overhead baselines, NOT equivalent
physics workloads, algorithm speedups, native allocation counts, or CI thresholds.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import gc
import hashlib
import importlib
import json
import math
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
REFERENCE_PLAN = ROOT / "tests/fixtures/mechanisms/mechanism_reference_execution_plan.v1.json"
CASES = (
    "default.empty",
    "reference.empty",
    "default.facility",
    "reference.room",
    "reference.room_variants",
    "reference.drag",
    "reference.mixed",
    "reference.heated_room",
)
LIMITATIONS = (
    "Facility and ReferencePhysicsBody have different existing component footprints; "
    "results compare system/construction overhead, not equivalent physics or algorithm speedup.",
    "Step timings cover one normal maintained RuntimeFacade.step_batch call including Python "
    "binding/scheduler overhead; setup includes reset/environment/owner admission/materialization.",
    "Timing and tracemalloc runs are separate. Tracemalloc covers traced Python allocations only, "
    "not native Flecs/engine allocations or total entity memory.",
    "Linux smaps_rollup RSS deltas include all resident process memory and allocator/page caches, "
    "not native allocation counts. ru_maxrss is cumulative for this entire process, not per case.",
    "Cases/repeats share a process and native component/allocator caches. Use one --case and one "
    "--counts value per invocation for isolated comparisons. No thresholds or speedup claims.",
    "Facade admission, composition evidence and healthy completion are checked; this script "
    "does not inspect raw thermal state and is not a replacement for physics correctness tests.",
    "Git HEAD/worktree status, source hashes, and extension location/hash are diagnostic snapshots; "
    "they do not attest that the loaded binary was built from the recorded source.",
)


@dataclass(frozen=True)
class Case:
    name: str
    entities_per_world: int


def sha256_file(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def percentile(values: list[int], fraction: float) -> float:
    """Linear interpolation, with the method explicit in report metadata."""
    ordered = sorted(values)
    index = (len(ordered) - 1) * fraction
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower)


def latency_summary(values: list[int]) -> dict[str, float | int]:
    total_ns = sum(values)
    return {
        "samples": len(values),
        "mean_us": statistics.fmean(values) / 1000.0,
        "p50_us": percentile(values, 0.50) / 1000.0,
        "p95_us": percentile(values, 0.95) / 1000.0,
        "min_us": min(values) / 1000.0,
        "max_us": max(values) / 1000.0,
        "total_seconds": total_ns / 1.0e9,
    }


def memory_snapshot() -> dict[str, Any]:
    rss = None
    peak_rss = None
    if sys.platform.startswith("linux"):
        try:
            for line in Path("/proc/self/smaps_rollup").read_text().splitlines():
                if line.startswith("Rss:"):
                    rss = int(line.split()[1]) * 1024
                    break
        except OSError:
            pass
        try:
            import resource

            peak_rss = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024
        except (ImportError, OSError):
            pass
    return {
        "linux_current_rss_bytes": rss,
        "linux_process_cumulative_peak_rss_bytes": peak_rss,
        "python_traced_current_bytes": tracemalloc.get_traced_memory()[0]
        if tracemalloc.is_tracing()
        else None,
        "python_traced_peak_bytes": tracemalloc.get_traced_memory()[1]
        if tracemalloc.is_tracing()
        else None,
    }


def _git_output(*args: str) -> str | None:
    # File-backed stdout works in hosts which restrict captured stdio pipes.
    try:
        with tempfile.TemporaryFile() as output:
            result = subprocess.run(
                ["git", *args],
                cwd=ROOT,
                stdout=output,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            if result.returncode == 0:
                output.seek(0)
                return output.read().decode("utf-8", errors="replace").strip()
    except OSError:
        pass
    return None


def git_revision() -> str | None:
    return _git_output("rev-parse", "HEAD")


def git_worktree_status() -> str:
    """Snapshot tracked/staged and untracked changes; ignored files are excluded."""
    status = _git_output("status", "--porcelain=v1", "--untracked-files=normal")
    if status is None:
        return "unknown"
    return "dirty" if status else "clean"


def load_runtime() -> Any:
    # Keep --help/--list-cases source-only. Never fall back to an installed wheel
    # or the parent checkout's potentially stale engine.
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from python.runtime_bootstrap import ensure_repo_imports

    ensure_repo_imports()
    native = importlib.import_module("ef_py")
    artifact = Path(native.__file__).resolve()
    if not artifact.is_relative_to(ROOT):
        raise RuntimeError(f"Benchmark requires an ef_py build in this worktree: {artifact}")
    native.set_log_level("off")
    return native


def make_capabilities(native: Any, source_name: str) -> list[Any]:
    token = source_name.lower()
    kinds = [("survivability", "health_and_damage_model")]
    if source_name == "Facility":
        kinds.extend((("sensing", "inline_sensor"), ("communication", "data_link")))
    result = []
    for family, kind in kinds:
        capability = native.PlatformCapability()
        capability.capability_id = f"platform.capability.{token}.{kind}"
        capability.family = family
        capability.capability_type = kind
        capability.implementation_ref = f"platform.definition.{token}"
        capability.evidence_refs = [f"benchmark.reference_physics.{token}.{kind}"]
        result.append(capability)
    return result


def make_typed_spawn(
    native: Any, graphs: dict[str, Any], case: Case, world: int, index: int
) -> Any:
    """Author descriptors; the real selected owner still performs all admission."""
    from python.mechanisms.ports import MechanismBindingReference

    source_name = "Facility" if case.name == "default.facility" else "ReferencePhysicsBody"
    token = source_name.lower()
    capabilities = make_capabilities(native, source_name)
    bundle = native.CapabilityBundle()
    bundle.bundle_id = f"platform.bundle.{token}"
    bundle.source_type_name = source_name
    bundle.capabilities = capabilities
    bundle.template_evidence_ref = f"platform.evidence.{token}.bundle_template"
    bundle.evidence_refs = ["benchmark.reference_physics.maintained_typed_setup"]
    bundle.type_name_projection_preserved = False
    plan = native.ResolvedPlatformSpawnPlan()
    plan.plan_id = f"platform.plan.{token}"
    plan.source_request_kind = "typed_platform_request"
    plan.source_type_name = source_name
    plan.capability_bundle_id = bundle.bundle_id
    plan.resolved_platform_definition_ref = f"platform.definition.{token}"
    plan.materialization_strategy = "resolved_spawn_plan_bridge"
    plan.template_evidence_ref = bundle.template_evidence_ref
    plan.resolution_evidence_ref = f"platform.evidence.{token}.plan_resolution"
    plan.materialization_evidence_ref = f"platform.evidence.{token}.factory_materialization"
    plan.evidence_refs = bundle.evidence_refs
    plan.resolved_capabilities = capabilities
    plan.type_name_projection_preserved = False
    plan.admitted = True  # A wire assertion only; never substitutes owner checks.
    kind = case.name.split(".", 1)[1]
    if kind == "mixed":
        kind = "room" if index % 2 == 0 else "drag"
    overrides: dict[str, Any] = {}
    if kind == "room_variants":
        kind = "room"
        overrides = {
            "thermal_integrate": {
                "thermal_capacity_j_per_k": 120000.0 + index * 100.0,
                "initial_temperature_k": 280.0 + index * 0.001,
            }
        }
    if source_name == "ReferencePhysicsBody":
        authored = MechanismBindingReference.from_graph(
            f"benchmark.w{world}.e{index}", graphs[kind], overrides
        )
        binding = native.MechanismBindingDescriptor()
        for name, value in asdict(authored).items():
            setattr(binding, name, value)
        plan.mechanism_bindings = [binding]
    request = native.TypedPlatformSpawnRequest()
    request.world_index = world
    request.side = native.Side.Neutral
    request.request_id = f"benchmark.{case.name}.w{world}.e{index}"
    request.entity_name = request.request_id
    request.source_type_name = source_name
    request.x = float(index * 20)
    request.z = 0.0
    request.vx = 5.0 if kind == "drag" else 0.0
    request.capability_bundle = bundle
    request.resolved_spawn_plan = plan
    request.facade_evidence_refs = ["benchmark.reference_physics.maintained_typed_setup"]
    request.type_name_projection_preserved = False
    return request


def make_setup(native: Any, graphs: dict[str, Any], case: Case, args: argparse.Namespace) -> Any:
    setup = native.BatchWorldSetupRequest()
    setup.seeds = [(args.seed + world) & 0xFFFFFFFF for world in range(args.worlds)]
    setup.time_steps = [args.dt] * args.worlds
    winds = []
    for world in range(args.worlds):
        wind = native.WorldWindAssignment()
        wind.world_index = world
        wind.speed_mps = 1.0
        wind.dir_from_deg = 270.0
        winds.append(wind)
    setup.wind_assignments = winds
    setup.typed_platform_spawn_requests = [
        make_typed_spawn(native, graphs, case, world, index)
        for world in range(args.worlds)
        for index in range(case.entities_per_world)
    ]
    return setup


def validate_setup(facade: Any, result: Any, expected: int) -> None:
    outcomes = list(result.typed_platform_spawn_results)
    if len(outcomes) != expected:
        raise RuntimeError(f"Expected {expected} typed outcomes, received {len(outcomes)}")
    for outcome in outcomes:
        if not (
            outcome.admitted
            and outcome.materialized
            and not outcome.fail_closed
            and outcome.entity_id > 0
            and outcome.setup_surface == "maintained_typed_setup"
        ):
            raise RuntimeError(
                f"Owner rejected {outcome.request_id}: {outcome.rejection_reason}; "
                f"surface={outcome.setup_surface}; errors={outcome.errors}"
            )
    require_healthy(facade)


def require_healthy(facade: Any) -> None:
    status = facade.batch_failure_status()
    if not status.healthy:
        raise RuntimeError(f"Native batch failed: {status.failure_reason}")


def _world_stage_evidence(
    facade: Any, result: Any, setup: Any, graphs: dict[str, Any], reference: bool
) -> dict[str, Any]:
    """Qualify only admitted workloads, outside timing and on the executing facade."""
    from python.mechanisms.reference_physics import project_reference_physics_qualification

    catalog = facade.maintained_stage_node_manifests()
    stages = {item.node_id: item for item in catalog}
    if not stages or len(stages) != len(catalog):
        raise RuntimeError("Missing or ambiguous maintained stage catalog")
    topologies = result.cpu_scheduler_topology_json
    indices = [world.world_index for world in result.evidence.world_instances]
    if indices != list(range(len(setup.seeds))) or len(topologies) != len(indices):
        raise RuntimeError("Composition and scheduler World coverage disagree")
    authored = {(graph.graph_id, graph.identity_digest): graph for graph in graphs.values()}
    workloads: list[dict[tuple[str, str], int]] = [{} for _ in indices]
    for request in setup.typed_platform_spawn_requests:
        workload = workloads[request.world_index]
        bindings = request.resolved_spawn_plan.mechanism_bindings
        if len(bindings) != int(reference):
            raise RuntimeError("Unexpected mechanism binding count on admitted body")
        for binding in bindings:
            key = (binding.graph_id, binding.graph_identity_digest)
            if key not in authored:
                raise RuntimeError("Admitted mechanism has no matching authored graph")
            workload[key] = workload.get(key, 0) + 1

    worlds = []
    for index, workload in enumerate(workloads):
        order = json.loads(topologies[index])["active_pipeline_order"]
        if workload and not order:
            raise RuntimeError("Missing realized reference pipeline order")
        qualifications = []
        for key, count in sorted(workload.items()):
            projection = project_reference_physics_qualification(
                authored[key], stages, pipeline_order=order
            )
            qualifications.append({
                "graph_id": key[0], "graph_identity_digest": key[1], "binding_count": count,
                "projected_graph_identity_digest": projection.graph_identity_digest,
                "manifest_registry_digest": projection.manifest_registry_digest,
                "qualification_identity_digest": projection.identity_digest,
                "qualification_only": projection.qualification_only,
            })
        worlds.append({
            "world_index": index,
            "reference_pipeline_order": [
                name for name in order if name.removeprefix("::").startswith("EFReference")
            ],
            "qualified_graphs": qualifications,
        })
    return {"maintained_stage_node_ids": sorted(stages), "world_stage_qualifications": worlds}


def composition_evidence(
    facade: Any, reference: bool, setup: Any, graphs: dict[str, Any]
) -> dict[str, Any]:
    result = facade.export_composition_evidence()
    if not result.available:
        raise RuntimeError(
            f"Composition evidence missing: {result.error_code}: {result.error_detail}"
        )
    evidence = result.evidence
    expected = "builtin.mechanism_reference.v1" if reference else "builtin.default_compatibility"
    if evidence.composition_id != expected:
        raise RuntimeError(
            f"Unexpected selected composition {evidence.composition_id}, need {expected}"
        )
    if evidence.backend.backend_profile_id != "cpu_exact.reference":
        raise RuntimeError(
            f"Expected normal exact CPU backend, got {evidence.backend.backend_profile_id}"
        )
    if evidence.backend.provider_id != "builtin.backend.flecs_cpu":
        raise RuntimeError(
            f"Expected native Flecs CPU provider, got {evidence.backend.provider_id}"
        )
    report = {
        name: getattr(evidence, name)
        for name in (
            "composition_id",
            "requested_manifest_sha256",
            "resolved_manifest_sha256",
            "executable_graph_sha256",
            "evidence_sha256",
        )
    }
    report["backend_profile_id"] = evidence.backend.backend_profile_id
    report["backend_provider_id"] = evidence.backend.provider_id
    report.update(_world_stage_evidence(facade, result, setup, graphs, reference))
    return report


def construct(native: Any, case: Case, args: argparse.Namespace, closed_plan: str) -> Any:
    if case.name.startswith("reference."):
        return native.RuntimeFacade(args.worlds, closed_plan)
    return native.RuntimeFacade(args.worlds)


def timing_run(
    native: Any, graphs: dict[str, Any], case: Case, args: argparse.Namespace, closed_plan: str
) -> dict[str, Any]:
    gc.collect()
    before = memory_snapshot()
    start = time.perf_counter_ns()
    facade = construct(native, case, args, closed_plan)
    construction_ns = time.perf_counter_ns() - start
    facade.set_worker_threads(args.threads)
    start = time.perf_counter_ns()
    setup = make_setup(native, graphs, case, args)
    authoring_ns = time.perf_counter_ns() - start
    start = time.perf_counter_ns()
    result = facade.apply_world_setup(setup)
    setup_ns = time.perf_counter_ns() - start
    validate_setup(facade, result, case.entities_per_world * args.worlds)
    for _ in range(args.warmup):
        facade.step_batch()
    require_healthy(facade)
    samples = []
    for _ in range(args.steps):
        start = time.perf_counter_ns()
        facade.step_batch()
        samples.append(time.perf_counter_ns() - start)
    require_healthy(facade)
    elapsed = sum(samples) / 1.0e9
    measurement = {
        "construction_us": construction_ns / 1000.0,
        "python_setup_authoring_us": authoring_ns / 1000.0,
        "native_typed_setup_us": setup_ns / 1000.0,
        "step_batch": latency_summary(samples),
        "world_steps_per_second": args.worlds * args.steps / elapsed,
        "entity_steps_per_second": case.entities_per_world * args.worlds * args.steps / elapsed
        if case.entities_per_world
        else None,
        "effective_worker_threads": facade.effective_worker_threads(),
        "memory_before_construction": before,
        "memory_after_steps": memory_snapshot(),
        "composition_evidence": composition_evidence(
            facade, case.name.startswith("reference."), setup, graphs
        ),
        "native_batch_healthy": True,
    }
    del facade, setup, result
    gc.collect()
    measurement["memory_after_release"] = memory_snapshot()
    return measurement


def memory_run(
    native: Any, graphs: dict[str, Any], case: Case, args: argparse.Namespace, closed_plan: str
) -> dict[str, Any]:
    gc.collect()
    tracemalloc.start()
    try:
        before = memory_snapshot()
        facade = construct(native, case, args, closed_plan)
        facade.set_worker_threads(args.threads)
        after_world = memory_snapshot()
        setup = make_setup(native, graphs, case, args)
        result = facade.apply_world_setup(setup)
        validate_setup(facade, result, case.entities_per_world * args.worlds)
        after_setup = memory_snapshot()
        for _ in range(args.memory_steps):
            facade.step_batch()
        require_healthy(facade)
        after_step = memory_snapshot()
        del facade, setup, result
        gc.collect()
        estimates = {}
        for field in ("python_traced_current_bytes", "linux_current_rss_bytes"):
            if before[field] is None or after_world[field] is None or after_setup[field] is None:
                world_delta = None
                setup_delta = None
            else:
                world_delta = after_world[field] - before[field]
                setup_delta = after_setup[field] - after_world[field]
            entities = case.entities_per_world * args.worlds
            estimates[field] = {
                "construction_delta_bytes": world_delta,
                "construction_delta_bytes_per_world": None
                if world_delta is None
                else world_delta / args.worlds,
                "typed_setup_delta_bytes_including_python_dtos": setup_delta,
                "typed_setup_delta_bytes_per_entity_including_python_dtos": None
                if setup_delta is None or entities == 0
                else setup_delta / entities,
            }
        return {
            "before_construction": before,
            "after_world_construction": after_world,
            "after_typed_setup": after_setup,
            "after_steps": after_step,
            "after_release": memory_snapshot(),
            "delta_estimates_not_native_allocation_counts": estimates,
            "scope": "separate untimed Python-traced allocation/RSS run; not native allocation counts",
        }
    finally:
        tracemalloc.stop()


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    cli.add_argument(
        "--case", action="append", choices=CASES, help="Repeat to select cases; default all"
    )
    cli.add_argument(
        "--counts", default="1,32,256", help="Comma-separated positive entities per world"
    )
    cli.add_argument("--worlds", type=int, default=1)
    cli.add_argument("--threads", type=int, default=1)
    cli.add_argument("--steps", type=int, default=200)
    cli.add_argument("--warmup", type=int, default=20)
    cli.add_argument("--repeats", type=int, default=3)
    cli.add_argument("--dt", type=float, default=0.05)
    cli.add_argument("--seed", type=int, default=458)
    cli.add_argument("--memory-steps", type=int, default=5)
    cli.add_argument("--no-memory", action="store_true", help="Skip the separate tracemalloc run")
    cli.add_argument("--reference-plan", type=Path, default=REFERENCE_PLAN)
    cli.add_argument("--output", type=Path, help="JSON file; otherwise write JSON to stdout")
    cli.add_argument(
        "--list-cases", action="store_true", help="List case names without native imports"
    )
    return cli


def main(argv: list[str] | None = None) -> int:
    cli = parser()
    args = cli.parse_args(argv)
    if args.list_cases:
        print("\n".join(CASES))
        return 0
    try:
        counts = sorted(set(int(value) for value in args.counts.split(",")))
    except ValueError:
        cli.error("--counts must be comma-separated positive integers")
    if not counts or min(counts) <= 0:
        cli.error("--counts must be positive")
    for field in ("worlds", "threads", "steps", "repeats"):
        if getattr(args, field) <= 0:
            cli.error(f"--{field} must be positive")
    if args.warmup < 0 or args.memory_steps < 0:
        cli.error("--warmup and --memory-steps must be nonnegative")
    if not math.isfinite(args.dt) or not 0.0 < args.dt <= 5.0:
        cli.error("--dt must be finite in (0, 5] seconds (bounded drag stability contract)")
    selected = args.case or list(CASES)
    cases = [
        Case(name, count)
        for name in dict.fromkeys(selected)
        for count in ([0] if name.endswith(".empty") else counts)
        if name != "reference.mixed" or count >= 2
    ]
    if not cases:
        cli.error("selected cases/counts are empty; mixed requires at least two entities")
    native = load_runtime()
    from python.mechanisms.reference_physics import (
        heated_room_graph,
        linear_drag_graph,
        room_temperature_graph,
    )

    graphs = {
        "room": room_temperature_graph(),
        "drag": linear_drag_graph(),
        "heated_room": heated_room_graph(),
    }
    closed_plan = args.reference_plan.read_text(encoding="utf-8")
    source_paths = (
        Path(__file__).resolve(),
        ROOT / "python/mechanisms/reference_physics.py",
        ROOT / "src/components/physics/reference_physics.h",
        ROOT / "src/systems/physics/reference_physics_systems.cpp",
        ROOT / "src/models/physics/reference_physics_admission.h",
        ROOT / "src/models/core/default_unit_factory.h",
        ROOT / "src/core/engine/system_contribution_registry.cpp",
    )
    extension = Path(native.__file__).resolve()
    report: dict[str, Any] = {
        "schema_version": "echelon_forge.reference_physics_cost.v1",
        "report_authority": "diagnostic_non_authoritative",
        "thresholds": None,
        "limitations": list(LIMITATIONS),
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "machine": platform.machine(),
            "cpu_count": os.cpu_count(),
            "git_head": git_revision(),
            "git_worktree_status": git_worktree_status(),
            "repo_root": str(ROOT),
            "ef_py_path": str(extension),
            "ef_py_sha256": sha256_file(extension),
            "CMO_BUILD_DIR": os.environ.get("CMO_BUILD_DIR"),
            "native_log_level": "off",
            "clock": vars(time.get_clock_info("perf_counter")),
            "percentile_method": "linear interpolation of sorted per-call nanoseconds",
            "reference_plan_path": str(args.reference_plan.resolve()),
            "reference_plan_sha256": sha256_file(args.reference_plan),
            "source_sha256": {
                str(path.relative_to(ROOT)): sha256_file(path) for path in source_paths
            },
            "graph_sha256": {key: graph.identity_digest for key, graph in graphs.items()},
        },
        "settings": {
            name: str(value) if isinstance(value, Path) else value
            for name, value in vars(args).items()
        },
        "cases": [],
    }
    for case in cases:
        print(f"Measuring {case.name}: {case.entities_per_world} entities/world", file=sys.stderr)
        row = {
            **asdict(case),
            "total_entities": case.entities_per_world * args.worlds,
            "timing_repeats": [
                timing_run(native, graphs, case, args, closed_plan) for _ in range(args.repeats)
            ],
            "memory_measurement": None
            if args.no_memory
            else memory_run(native, graphs, case, args, closed_plan),
        }
        report["cases"].append(row)
    text = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8", newline="\n")
        print(f"Wrote {args.output}", file=sys.stderr)
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
