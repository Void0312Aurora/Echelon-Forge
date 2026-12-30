from __future__ import annotations

import json
import hashlib
from dataclasses import replace
from pathlib import Path

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from python.experiment.definition import (
    ConfigComposition,
    EvaluationProtocol,
    Experiment,
    ExperimentRegistry,
    ScenarioRef,
    SeedSpec,
)
from python.experiment.resolved_input_lock import (
    InputLockError,
    ResolvedInputLock,
    build_resolved_input_lock,
    compare_resolved_input_locks,
    join_run_receipt,
    join_run_receipt_path,
    load_resolved_input_lock_path,
    project_compiled_scenario_dependencies,
    project_native_composition_evidence,
    canonical_json_bytes,
    _completion_evidence_is_structurally_complete,
)
from python.scenario.compiler import ScenarioCompiler
from python.tasking_contracts.failure_domains import (
    WorldOutcome,
    WorldState,
    build_batch_outcome,
    project_unresolved_batch_fault,
)
from tests.support.run_receipt_qualification import build_run_receipt


def test_input_lock_rejects_mutated_compiler_snapshot_with_unchanged_source(tmp_path):
    path = tmp_path / "scenario.json"
    path.write_text('{"entities": [], "meta": {"stage": "qualification"}}', encoding="utf-8")
    compiled = ScenarioCompiler.compile_path(str(path))
    original_mtimes = compiled.dependency_mtimes_ns
    compiled.merged_scenario_data["meta"]["stage"] = "changed"
    assert compiled.dependency_mtimes_ns == original_mtimes
    with pytest.raises(InputLockError, match="dependencies_stale"):
        project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)


def test_input_lock_rejects_same_mtime_replacement_without_relabeling_compiled_fact(tmp_path):
    path = tmp_path / "scenario.json"
    path.write_text('{"entities": [], "meta": {"stage": "compiled"}}', encoding="utf-8")
    compiled = ScenarioCompiler.compile_path(str(path))
    before = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    stamp = path.stat()
    path.write_text('{"entities": [], "meta": {"stage": "replaced"}}', encoding="utf-8")
    import os

    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert not compiled.is_fresh()
    assert compiled.semantic_dependency_facts[0].content_digest == before["scenario.json"]["content_digest"]
    with pytest.raises(InputLockError, match="scenario_dependencies_stale"):
        project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    replacement = ScenarioCompiler.compile_path(str(path))
    assert replacement is not compiled
    assert project_compiled_scenario_dependencies(replacement, repo_root=tmp_path) != before


@pytest.mark.parametrize("with_import", [False, True])
def test_inline_compiler_dependency_projection_fails_closed(tmp_path, with_import):
    imported = tmp_path / "imported.json"
    imported.write_text('{"entities": []}', encoding="utf-8")
    for label in ("first", "different"):
        data = {"entities": [], "meta": {"stage": label}}
        if with_import:
            data["imports"] = [{"file": str(imported)}]
        compiled = ScenarioCompiler.compile_data(data)
        with pytest.raises(InputLockError, match="inline_scenario_reference_unsupported"):
            project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)


def test_compile_data_source_path_does_not_claim_file_provenance(tmp_path):
    path = tmp_path / "scenario.json"
    path.write_text('{"entities": []}', encoding="utf-8")
    data = {"entities": [], "meta": {"source": "memory-not-file"}}
    compiled = ScenarioCompiler.compile_data(data, source_path=str(path))
    assert compiled.instantiate() == data
    with pytest.raises(InputLockError, match="dependency_facts_incomplete"):
        project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)


def test_lock_builder_rejects_mixed_current_scenario_and_compiled_dependencies(tmp_path):
    path = tmp_path / "scenario.json"
    path.write_text('{"entities": [], "meta": {"stage": "compiled"}}', encoding="utf-8")
    compiled = ScenarioCompiler.compile_path(str(path))
    dependencies = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    experiment = Experiment(
        "local_lock_v1",
        ScenarioRef("scenario.json"),
        ConfigComposition("air_base_v1", {"n_envs": 2}),
        SeedSpec((101, 103)),
        "smoke",
    )
    stamp = path.stat()
    path.write_text('{"entities": [], "meta": {"stage": "replaced"}}', encoding="utf-8")
    import os

    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    with pytest.raises(InputLockError, match="scenario_content_dependency_mismatch"):
        build_resolved_input_lock(
            experiment, _registry(), repo_root=tmp_path, dependencies=dependencies
        )
    with pytest.raises(InputLockError, match="scenario_dependencies_stale"):
        build_resolved_input_lock(
            experiment, _registry(), repo_root=tmp_path, dependencies=dependencies,
            compiled_scenario=compiled,
        )
    replacement = ScenarioCompiler.compile_path(str(path))
    selected = project_compiled_scenario_dependencies(replacement, repo_root=tmp_path)
    lock = build_resolved_input_lock(
        experiment, _registry(), repo_root=tmp_path, dependencies=selected,
        compiled_scenario=replacement,
    )
    assert lock.as_dict()["input_lock"]["scenario"]["content_digest"] == selected[
        "scenario.json"
    ]["content_digest"]


def test_compiled_builder_keeps_other_owners_refs_and_requires_complete_scenario_closure(tmp_path):
    path = tmp_path / _experiment().scenario.path
    path.parent.mkdir(parents=True)
    path.write_text('{"entities": []}', encoding="utf-8")
    compiled = ScenarioCompiler.compile_path(str(path))
    dependencies = project_compiled_scenario_dependencies(compiled, repo_root=tmp_path)
    dependencies["policy"] = {"id": "p.v1", "digest": "opaque-policy-ref"}
    lock = build_resolved_input_lock(
        _experiment(), _registry(), repo_root=tmp_path, dependencies=dependencies,
        compiled_scenario=compiled,
    )
    assert lock.as_dict()["input_lock"]["dependencies"] == dependencies
    projected = build_resolved_input_lock(
        _experiment(), _registry(), repo_root=tmp_path, compiled_scenario=compiled,
    )
    assert "policy" not in projected.as_dict()["input_lock"]["dependencies"]
    for replacement in ({}, {**dependencies, "former.json": dependencies[_experiment().scenario.path]}):
        with pytest.raises(InputLockError, match="compiled_scenario_dependencies_mismatch"):
            build_resolved_input_lock(
                _experiment(), _registry(), repo_root=tmp_path, dependencies=replacement,
                compiled_scenario=compiled,
            )


def test_compiled_builder_requires_repo_root_matching_source_and_fresh_snapshot(tmp_path):
    path = tmp_path / _experiment().scenario.path
    path.parent.mkdir(parents=True)
    path.write_text('{"entities": [], "meta": {"stage": "original"}}', encoding="utf-8")
    compiled = ScenarioCompiler.compile_path(str(path))
    with pytest.raises(InputLockError, match="repo_root_required"):
        build_resolved_input_lock(_experiment(), _registry(), compiled_scenario=compiled)
    other = replace(_experiment(), scenario=ScenarioRef("different.json"))
    with pytest.raises(InputLockError, match="compiled_scenario_reference_mismatch"):
        build_resolved_input_lock(other, _registry(), repo_root=tmp_path, compiled_scenario=compiled)
    compiled.merged_scenario_data["meta"]["stage"] = "changed"
    with pytest.raises(InputLockError, match="dependencies_stale"):
        build_resolved_input_lock(
            _experiment(), _registry(), repo_root=tmp_path, compiled_scenario=compiled,
        )


def _registry() -> ExperimentRegistry:
    registry = ExperimentRegistry()
    registry.register_config_base("air_base_v1", {"mode": "air", "n_envs": 1})
    registry.register_evaluation_protocol(EvaluationProtocol("smoke", "bounded smoke"))
    return registry


def _experiment(seeds: SeedSpec | None = None) -> Experiment:
    return Experiment(
        "air_lock_v1",
        ScenarioRef("scenarios/test/test_free_fall.json"),
        ConfigComposition("air_base_v1", {"n_envs": 2}),
        seeds or SeedSpec((101, 103)),
        "smoke",
    )



def test_qualification_builder_uses_common_bound_owner_plan(monkeypatch):
    from python.experiment import definition, resolved_input_lock

    registry = _registry()
    experiment = _experiment()
    calls = []
    real_bind = definition.bind_references

    def observe_binding(declarations, references, required_slots):
        result = real_bind(declarations, references, required_slots)
        calls.append(result)
        return result

    def obsolete_lookup(*args):
        pytest.fail("qualification path bypassed common owner reference binding")

    monkeypatch.setattr(definition, "bind_references", observe_binding)
    monkeypatch.setattr(registry, "config_base", obsolete_lookup)
    monkeypatch.setattr(registry, "evaluation_protocol", obsolete_lookup)
    lock = build_resolved_input_lock(experiment, registry)
    assert lock.as_dict()["input_lock"]["config"] == {"mode": "air", "n_envs": 2}
    assert lock.as_dict()["input_lock"]["evaluation_protocol"] == {
        "name": "smoke", "description": "bounded smoke",
    }
    assert len(calls) == 1
    assert tuple(ref.slot for ref in calls[0].bindings.references) == ("config_base", "evaluation_protocol")
    assert registry.experiments == ()
    assert resolved_input_lock.resolve_experiment is definition.resolve_experiment

def _receipt_payload():
    vector = json.loads(
        (Path(__file__).resolve().parents[2]
         / "tests/architecture/composition/fixtures/run_receipt.v1.json").read_text(encoding="utf-8")
    )
    return json.loads(vector["canonical_envelope_json"])["payload"]


def _native(topology: str = "topo-a") -> dict[str, object]:
    payload = _receipt_payload()
    return {
        "resolved_manifest_sha256": "1" * 64,
        "executable_graph_sha256": "2" * 64,
        "realized_topology_digest": hashlib.sha256(topology.encode()).hexdigest(),
        "host_mode": "native_cpp",
        "input_lock_semantics_executed": True,  # Synthetic owner-contract observation.
        "receipt_world_bindings": [
            {
                "world_index": index,
                "world_id": f"world-{index + 1}",
                "host_boot_id": payload["host_boot_id"],
                "incarnation_epoch": payload["incarnation_epoch"],
                "world_epoch": payload["execution_scope"]["epochs"]["world"],
            }
            for index in range(2)
        ],
    }


def _receipt(candidate):
    payload = _receipt_payload()
    payload["inputs"]["artifacts"]["resolved_input_lock"] = candidate.digest
    payload["execution_scope"]["world_ids"] = ["world-1", "world-2"]
    return build_run_receipt(**payload)


def _completed_lock(*args, **kwargs):
    """Synthetic owner receipt fixture, not a claim of an actual run."""
    native = kwargs.pop("native_runtime", _native())
    native.setdefault("receipt_world_bindings", _native()["receipt_world_bindings"])
    candidate = build_resolved_input_lock(*args, **kwargs)
    outcome = build_batch_outcome(
        batch_generation_ref="g1",
        operation_ref="op1",
        operation="step",
        worlds=(
            WorldOutcome(0, WorldState.COMPLETED, True),
            WorldOutcome(1, WorldState.COMPLETED, True),
        ),
        expected_world_indices=frozenset({0, 1}),
    )
    return join_run_receipt(
        candidate, receipt=_receipt(candidate), native_runtime=native, outcome=outcome
    )


@pytest.mark.parametrize("field,value,error", [
    ("world_id", "world-other", "world_identity_mismatch"),
    ("world_id", "world-2", "world_identity_mismatch"),
    ("world_index", 2, "world_index_mismatch"),
    ("world_index", 1, "world_index_mismatch"),
    ("world_index", True, "world_index_invalid"),
    ("host_boot_id", "other-boot", "world_binding_mismatch:host_boot_id"),
    ("incarnation_epoch", "99", "world_binding_mismatch:incarnation_epoch"),
    ("world_epoch", "99", "world_binding_mismatch:world_epoch"),
])
def test_equal_world_counts_do_not_hide_wrong_native_world_binding(field, value, error):
    native = _native()
    native["receipt_world_bindings"][0][field] = value
    with pytest.raises(InputLockError, match=error):
        _completed_lock(_experiment(), _registry(), native_runtime=native)


def test_missing_native_world_binding_keeps_real_receipt_completion_unknown():
    completed = _completed_lock(_experiment(), _registry())
    candidate = build_resolved_input_lock(_experiment(), _registry())
    native = _native()
    native.pop("receipt_world_bindings")
    outcome = build_batch_outcome(
        batch_generation_ref="g1", operation_ref="op1", operation="step",
        worlds=(WorldOutcome(0, WorldState.COMPLETED, True), WorldOutcome(1, WorldState.COMPLETED, True)),
        expected_world_indices=frozenset({0, 1}),
    )
    joined = join_run_receipt(candidate, receipt=_receipt(candidate), native_runtime=native, outcome=outcome)
    assert joined.status == "unknown"
    assert joined.as_dict()["completion_evidence"]["world_scope"] is None
    assert not compare_resolved_input_locks(joined, completed).comparable


def test_native_world_binding_does_not_infer_identity_from_receipt_array_order():
    candidate = build_resolved_input_lock(_experiment(), _registry())
    receipt = _receipt(candidate)
    native = _native()
    native["receipt_world_bindings"].reverse()
    outcome = build_batch_outcome(
        batch_generation_ref="g1", operation_ref="op1", operation="step",
        worlds=(WorldOutcome(0, WorldState.COMPLETED, True), WorldOutcome(1, WorldState.COMPLETED, True)),
        expected_world_indices=frozenset({0, 1}),
    )
    joined = join_run_receipt(candidate, receipt=receipt, native_runtime=native, outcome=outcome)
    assert joined.status == "completed"
    assert compare_resolved_input_locks(joined, joined).comparable


@pytest.mark.parametrize("changed", ["scope", "native", "coverage"])
def test_comparison_rechecks_joined_world_scope_and_coverage(changed):
    completed = _completed_lock(_experiment(), _registry())
    document = completed.as_dict()
    if changed == "scope":
        document["completion_evidence"]["world_scope"]["bindings"][0]["world_id"] = "other-world"
    elif changed == "native":
        document["native_runtime"]["receipt_world_bindings"] = _native()["receipt_world_bindings"]
        document["native_runtime"]["receipt_world_bindings"][0]["world_id"] = "other-world"
    else:
        document["completion_evidence"]["outcome"]["worlds"].pop()
    forged = ResolvedInputLock(document, completed.digest)
    assert compare_resolved_input_locks(forged, forged).differences == ("completion_evidence",)


def test_lock_is_canonical_under_scenario_json_key_order(tmp_path) -> None:
    path = tmp_path / "scenarios/test/test_free_fall.json"
    path.parent.mkdir(parents=True)
    first = {"b": 2, "a": {"z": 1, "y": 0}}
    path.write_text(json.dumps(first), encoding="utf-8")
    left = build_resolved_input_lock(
        _experiment(),
        _registry(),
        repo_root=tmp_path,
        dependencies={"scenario": "sha:ignored-by-content"},
        native_runtime={"realized_topology_digest": "topo-1"},
    )
    path.write_text(json.dumps({"a": {"y": 0, "z": 1}, "b": 2}), encoding="utf-8")
    right = build_resolved_input_lock(
        _experiment(),
        _registry(),
        repo_root=tmp_path,
        dependencies={"scenario": "sha:ignored-by-content"},
        native_runtime={"realized_topology_digest": "topo-1"},
    )
    assert left.digest == right.digest


def test_empty_declared_seeds_require_effective_seed_record() -> None:
    with pytest.raises(InputLockError, match="effective_seed_set_required"):
        build_resolved_input_lock(_experiment(SeedSpec()), _registry())
    lock = build_resolved_input_lock(_experiment(SeedSpec()), _registry(), effective_seeds=(7, 11))
    assert lock.as_dict()["input_lock"]["effective_seed_set"] == [7, 11]


def test_dependency_order_does_not_change_identity() -> None:
    left = build_resolved_input_lock(
        _experiment(),
        _registry(),
        dependencies={"content": "sha:content", "policy": {"id": "p.v1", "digest": "d"}},
    )
    right = build_resolved_input_lock(
        _experiment(),
        _registry(),
        dependencies={"policy": {"digest": "d", "id": "p.v1"}, "content": "sha:content"},
    )
    assert left.digest == right.digest


def test_missing_scenario_is_rejected_when_root_is_supplied(tmp_path) -> None:
    with pytest.raises(InputLockError, match="does not exist"):
        build_resolved_input_lock(_experiment(), _registry(), repo_root=tmp_path)


def test_candidate_status_is_not_claimed_comparable() -> None:
    candidate = build_resolved_input_lock(_experiment(), _registry())
    assert compare_resolved_input_locks(candidate, candidate).comparable is False


def test_failed_or_unknown_runs_are_not_comparable() -> None:
    failed = build_resolved_input_lock(_experiment(), _registry(), status="failed")
    unknown = build_resolved_input_lock(_experiment(), _registry(), status="unknown")
    result = compare_resolved_input_locks(failed, unknown)
    assert result.comparable is False
    assert result.differences == ("status",)


def test_completed_locks_require_same_realized_topology() -> None:
    left = _completed_lock(
        _experiment(),
        _registry(),
        status="completed",
        native_runtime=_native("topo-a"),
    )
    right = _completed_lock(
        _experiment(),
        _registry(),
        status="completed",
        native_runtime=_native("topo-b"),
    )
    result = compare_resolved_input_locks(left, right)
    assert result.comparable is False
    assert result.differences == ("realized_topology_digest",)


@pytest.mark.parametrize("host_mode", ["dark", "shadow", "", None])
def test_candidate_or_missing_host_scope_cannot_compare_with_production(host_mode) -> None:
    left = _completed_lock(_experiment(), _registry())
    native = _native()
    native["host_mode"] = host_mode
    right = _completed_lock(_experiment(), _registry(), native_runtime=native)
    result = compare_resolved_input_locks(left, right, intentional_axes=frozenset({"host_mode"}))
    assert not result.comparable
    assert result.differences == ("host_mode",)


@pytest.mark.parametrize("executed", [False, None])
def test_referenced_input_lock_is_not_executed_experiment_evidence(executed) -> None:
    native = _native()
    native["input_lock_semantics_executed"] = executed
    completed = _completed_lock(_experiment(), _registry(), native_runtime=native)
    result = compare_resolved_input_locks(completed, completed)
    assert not result.comparable
    assert result.differences == ("input_lock_semantics_executed",)


def test_policy_only_axis_can_be_declared_intentional() -> None:
    left = _completed_lock(
        _experiment(),
        _registry(),
        status="completed",
        policy={"id": "policy-a"},
        native_runtime=_native("topo-a"),
    )
    right = _completed_lock(
        _experiment(),
        _registry(),
        status="completed",
        policy={"id": "policy-b"},
        native_runtime=_native("topo-a"),
    )
    result = compare_resolved_input_locks(left, right, intentional_axes=frozenset({"policy"}))
    assert result.comparable is True


def test_completed_comparison_requires_complete_native_identity() -> None:
    left = _completed_lock(
        _experiment(),
        _registry(),
        status="completed",
        native_runtime={
            "realized_topology_digest": _native()["realized_topology_digest"],
            "host_mode": "native_cpp",
            "input_lock_semantics_executed": True,
        },
    )
    right = _completed_lock(
        _experiment(),
        _registry(),
        status="completed",
        native_runtime=_native("topo-a"),
    )
    result = compare_resolved_input_locks(left, right)
    assert result.comparable is False
    assert result.differences == ("executable_graph_sha256", "resolved_manifest_sha256")


def test_completed_comparison_checks_manifest_and_executable_identity() -> None:
    left_native = _native()
    right_native = _native()
    right_native["resolved_manifest_sha256"] = "3" * 64
    right_native["executable_graph_sha256"] = "4" * 64
    left = _completed_lock(
        _experiment(), _registry(), status="completed", native_runtime=left_native
    )
    right = _completed_lock(
        _experiment(), _registry(), status="completed", native_runtime=right_native
    )
    result = compare_resolved_input_locks(left, right)
    assert result.comparable is False
    assert result.differences == ("executable_graph_sha256", "resolved_manifest_sha256")


def test_lock_is_deeply_immutable_and_run_evidence_does_not_change_input_identity() -> None:
    candidate = build_resolved_input_lock(_experiment(), _registry())
    completed = _completed_lock(_experiment(), _registry())
    assert candidate.digest == completed.digest
    with pytest.raises(TypeError):
        candidate.document["input_lock"]["config"]["n_envs"] = 50


def test_claimed_completed_status_without_owner_receipt_is_not_comparable() -> None:
    claimed = build_resolved_input_lock(
        _experiment(), _registry(), status="completed", native_runtime=_native()
    )
    assert compare_resolved_input_locks(claimed, claimed).differences == ("completion_evidence",)


def test_truthy_but_incomplete_completion_evidence_is_not_comparable() -> None:
    claimed = build_resolved_input_lock(
        _experiment(), _registry(), status="completed", native_runtime=_native()
    )
    document = claimed.as_dict()
    document["completion_evidence"] = {"receipt_id": "caller-claim"}
    forged = ResolvedInputLock(document, claimed.digest)
    result = compare_resolved_input_locks(forged, forged)
    assert result.comparable is False
    assert result.differences == ("completion_evidence",)


def test_completion_evidence_rejects_receipt_binding_identity_drift() -> None:
    completed = _completed_lock(_experiment(), _registry())
    document = completed.as_dict()
    document["completion_evidence"]["receipt_binding"]["receipt_id"] = "other-receipt"
    forged = ResolvedInputLock(document, completed.digest)
    result = compare_resolved_input_locks(forged, forged)
    assert result.comparable is False
    assert result.differences == ("completion_evidence",)


def test_completed_receipt_cannot_hide_an_unknown_batch_outcome() -> None:
    candidate = build_resolved_input_lock(_experiment(), _registry())
    outcome = project_unresolved_batch_fault(
        batch_generation_ref="g1",
        operation_ref="op1",
        operation="step",
        expected_world_indices=frozenset({0, 1}),
        error_code="worker_exception",
    )
    observed = join_run_receipt(
        candidate, receipt=_receipt(candidate), native_runtime=_native(), outcome=outcome
    )
    assert observed.status == "unknown"
    assert not compare_resolved_input_locks(observed, observed).comparable


def test_receipt_input_binding_mismatch_is_rejected() -> None:
    candidate = build_resolved_input_lock(_experiment(), _registry())
    different = build_resolved_input_lock(_experiment(), _registry(), policy={"id": "changed"})
    outcome = project_unresolved_batch_fault(
        batch_generation_ref="g1",
        operation_ref="op1",
        operation="step",
        expected_world_indices=frozenset({0, 1}),
        error_code="worker_exception",
    )
    with pytest.raises(InputLockError, match="receipt_input_binding_mismatch"):
        join_run_receipt(
            candidate, receipt=_receipt(different), native_runtime=_native(), outcome=outcome
        )


def test_host_receipt_binding_is_preserved_and_checked() -> None:
    candidate = build_resolved_input_lock(_experiment(), _registry())
    receipt = _receipt(candidate)
    payload = receipt["payload"]
    native = _native()
    native["receipt_binding"] = {
        "receipt_id": payload["receipt_id"],
        "run_id": payload["run_id"],
        "attempt_id": payload["attempt_id"],
        "host_boot_id": payload["host_boot_id"],
        "writer_generation": payload["writer_generation"],
        "backend_system_graph_sha256": payload["backend"]["system_graph_sha256"],
        "native_validation_evidence_sha256": payload["results"]["native_validation"][
            "evidence_sha256"
        ],
        "durable_ack": payload["completion"]["durable_ack"],
    }
    outcome = build_batch_outcome(
        batch_generation_ref="g1",
        operation_ref="op1",
        operation="step",
        worlds=(
            WorldOutcome(0, WorldState.COMPLETED, True),
            WorldOutcome(1, WorldState.COMPLETED, True),
        ),
        expected_world_indices=frozenset({0, 1}),
    )
    joined = join_run_receipt(
        candidate, receipt=receipt, native_runtime=native, outcome=outcome
    )
    assert joined.as_dict()["completion_evidence"]["receipt_binding"] == native[
        "receipt_binding"
    ]

    mismatched = dict(native)
    mismatched["receipt_binding"] = dict(native["receipt_binding"])
    mismatched["receipt_binding"]["run_id"] = "other-run"
    with pytest.raises(InputLockError, match="receipt_binding_mismatch"):
        join_run_receipt(
            candidate, receipt=receipt, native_runtime=mismatched, outcome=outcome
        )


def test_top_level_native_receipt_fields_are_cross_checked_against_owner_receipt() -> None:
    candidate = build_resolved_input_lock(_experiment(), _registry())
    receipt = _receipt(candidate)
    payload = receipt["payload"]
    native = _native()
    native["backend_system_graph_sha256"] = payload["backend"]["system_graph_sha256"]
    native["native_validation_evidence_sha256"] = payload["results"]["native_validation"][
        "evidence_sha256"
    ]
    native["durable_ack"] = payload["completion"]["durable_ack"]
    outcome = build_batch_outcome(
        batch_generation_ref="g1",
        operation_ref="op1",
        operation="step",
        worlds=(
            WorldOutcome(0, WorldState.COMPLETED, True),
            WorldOutcome(1, WorldState.COMPLETED, True),
        ),
        expected_world_indices=frozenset({0, 1}),
    )
    joined = join_run_receipt(candidate, receipt=receipt, native_runtime=native, outcome=outcome)
    assert joined.status == "completed"

    native["backend_system_graph_sha256"] = "f" * 64
    with pytest.raises(InputLockError, match="native_receipt_binding_mismatch"):
        join_run_receipt(candidate, receipt=receipt, native_runtime=native, outcome=outcome)


def test_host_published_receipt_path_requires_canonical_owner_bytes(tmp_path) -> None:
    candidate = build_resolved_input_lock(_experiment(), _registry())
    receipt = _receipt(candidate)
    path = tmp_path / "run_receipt.json"
    path.write_bytes(json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    outcome = build_batch_outcome(
        batch_generation_ref="g1",
        operation_ref="op1",
        operation="step",
        worlds=(
            WorldOutcome(0, WorldState.COMPLETED, True),
            WorldOutcome(1, WorldState.COMPLETED, True),
        ),
        expected_world_indices=frozenset({0, 1}),
    )
    joined = join_run_receipt_path(
        candidate,
        receipt_path=path,
        native_runtime=_native(),
        outcome=outcome,
    )
    assert joined.status == "completed"

    path.write_text(" {\"not\": \"canonical\"} ", encoding="utf-8")
    with pytest.raises(InputLockError, match="receipt_not_canonical"):
        join_run_receipt_path(
            candidate,
            receipt_path=path,
            native_runtime=_native(),
            outcome=outcome,
        )


def test_receipt_file_transport_keeps_unicode_bytes_and_independent_framing(tmp_path):
    from python.composition.identity import authority_digest_sha256, canonical_v2_bytes
    from python.runtime_contracts.run_receipt import RunReceiptError

    candidate = build_resolved_input_lock(_experiment(), _registry())
    payload = _receipt(candidate)["payload"]
    # Owner-admitted text deliberately uses a decomposed grapheme and a
    # supplementary character. The file transport does not normalize/escape.
    payload["plan_binding"]["plan_location"] = "ledger://e\u0301/\U00010000"
    receipt = build_run_receipt(**payload)
    path = tmp_path / "receipt.json"
    raw = canonical_json_bytes(receipt)
    expected = json.dumps(receipt, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False).encode("utf-8")
    assert raw == expected
    assert "e\u0301/\U00010000".encode("utf-8") in raw
    assert hashlib.sha256(raw).hexdigest() != receipt["payload_sha256"]
    assert authority_digest_sha256(receipt["domain"], receipt["media_type"],
                                   canonical_v2_bytes(receipt["payload"])) == receipt["payload_sha256"]
    path.write_bytes(raw)

    def join():
        return join_run_receipt_path(candidate, receipt_path=path,
                                     native_runtime=_native(), outcome=_complete_outcome())

    assert join().status == "completed"

    # Escaping selected scalar text keeps the exact same decoded envelope
    # and owner payload digest, but is not the v1 file transport.
    escaped = json.dumps(receipt, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=True, allow_nan=False).encode("ascii")
    assert json.loads(escaped) == receipt
    assert escaped != raw
    path.write_bytes(escaped)
    with pytest.raises(InputLockError, match="receipt_not_canonical"):
        join()

    # Conversely, canonical file bytes do not grant valid payload identity.
    receipt["payload_sha256"] = hashlib.sha256(raw).hexdigest()
    path.write_bytes(canonical_json_bytes(receipt))
    with pytest.raises(RunReceiptError, match="detached payload digest mismatch"):
        join()


def test_receipt_file_preserves_float_token_but_owner_rejects_retyped_integer(tmp_path):
    from python.composition.identity import canonical_v2_bytes
    from python.runtime_contracts.run_receipt import RunReceiptError

    candidate = build_resolved_input_lock(_experiment(), _registry())
    receipt = _receipt(candidate)
    old_transport = canonical_json_bytes(receipt)
    old_v2_payload = canonical_v2_bytes(receipt["payload"])
    # Numeric v2 normalization alone does not enforce the receipt schema's
    # integer token requirement. File transport preserves the float spelling.
    receipt["payload"]["journal_last_sequence"] = -0.0
    assert canonical_v2_bytes(receipt["payload"]) == old_v2_payload
    raw = canonical_json_bytes(receipt)
    assert b'"journal_last_sequence":-0.0' in raw
    assert raw != old_transport
    path = tmp_path / "receipt.json"
    path.write_bytes(raw)
    with pytest.raises(RunReceiptError, match="non-negative interoperable integer"):
        join_run_receipt_path(candidate, receipt_path=path,
                              native_runtime=_native(), outcome=_complete_outcome())


def test_policy_axis_only_permits_policy_keys_in_training_configuration():
    registry = _registry()
    left = _completed_lock(_experiment(), registry, policy={"id": "a"})
    from dataclasses import replace

    right_experiment = replace(_experiment(), config=ConfigComposition(
        "air_base_v1", {"n_envs": 2, "policy": "b", "policy_kwargs": {"net_arch": [16]}}))
    right = _completed_lock(right_experiment, registry, policy={"id": "b"})
    assert compare_resolved_input_locks(left, right, intentional_axes=frozenset({"policy"})).comparable
    changed_budget = replace(_experiment(), config=ConfigComposition(
        "air_base_v1", {"n_envs": 2, "policy": "b", "total_timesteps": 999}))
    changed = _completed_lock(changed_budget, registry, policy={"id": "b"})
    result = compare_resolved_input_locks(left, changed, intentional_axes=frozenset({"policy"}))
    assert not result.comparable
    assert "config" in result.differences


def test_policy_axis_permits_nested_hyperparameters_policy_kwargs_only():
    from dataclasses import replace

    registry = _registry()
    left = _completed_lock(
        replace(
            _experiment(),
            config=ConfigComposition(
                "air_base_v1",
                {
                    "n_envs": 2,
                    "policy": "MultiInputPolicy",
                    "hyperparameters": {
                        "learning_rate": 3e-4,
                        "policy_kwargs": {"net_arch": [64, 64]},
                    },
                },
            ),
        ),
        registry,
        policy={"id": "a"},
    )
    right = _completed_lock(
        replace(
            _experiment(),
            config=ConfigComposition(
                "air_base_v1",
                {
                    "n_envs": 2,
                    "policy": "SquashedMultiInputPolicy",
                    "hyperparameters": {
                        "learning_rate": 3e-4,
                        "policy_kwargs": {"net_arch": [128, 128]},
                    },
                },
            ),
        ),
        registry,
        policy={"id": "b"},
    )
    assert compare_resolved_input_locks(left, right, intentional_axes=frozenset({"policy"})).comparable

    changed_lr = _completed_lock(
        replace(
            _experiment(),
            config=ConfigComposition(
                "air_base_v1",
                {
                    "n_envs": 2,
                    "policy": "SquashedMultiInputPolicy",
                    "hyperparameters": {
                        "learning_rate": 1e-4,
                        "policy_kwargs": {"net_arch": [128, 128]},
                    },
                },
            ),
        ),
        registry,
        policy={"id": "b"},
    )
    result = compare_resolved_input_locks(left, changed_lr, intentional_axes=frozenset({"policy"}))
    assert not result.comparable
    assert "config" in result.differences

def _complete_outcome():
    return build_batch_outcome(
        batch_generation_ref="g1", operation_ref="op1", operation="step",
        worlds=(WorldOutcome(0, WorldState.COMPLETED, True),
                WorldOutcome(1, WorldState.COMPLETED, True)),
        expected_world_indices=frozenset({0, 1}),
    )


def _receipt_case(tmp_path):
    """Synthetic owner-contract bytes exercise the file trust boundary."""
    candidate = build_resolved_input_lock(_experiment(), _registry())
    native = _native()
    topology = {"contract": "echelon_forge.cpu_scheduler_topology.v1", "nodes": ["fixture"]}
    native["realized_topology_digest"] = hashlib.sha256(canonical_json_bytes(topology)).hexdigest()
    documents = {
        "topology": {"sha256": native["realized_topology_digest"], "topology": topology},
        "world_scope": {"schema_version": "echelon_forge.runtime_world_scope_binding.v1",
                        "world_bindings": native["receipt_world_bindings"]},
    }
    payload = _receipt(candidate)["payload"]
    refs = []
    paths = {}
    for kind, name, media in (
        ("topology", "runtime-cpu-scheduler-topology", "runtime-cpu-scheduler-topology"),
        ("world_scope", "runtime-world-scope-binding", "runtime-world-scope-binding"),
    ):
        raw = canonical_json_bytes(documents[kind])
        digest = hashlib.sha256(raw).hexdigest()
        path = tmp_path / (kind + ".json")
        path.write_bytes(raw)
        paths[kind] = path
        native[kind + "_artifact_digest"] = digest
        refs.append({"name": name, "digest": digest, "size": len(raw),
                     "media_type": "application/vnd.echelon-forge." + media + ".v1+json",
                     "availability": "durable", "retention_class": "run-retained",
                     "retrieval_location": "ledger://blob-" + digest})
    payload["results"]["output_artifacts"] = sorted(refs, key=lambda item: item["name"])
    receipt = build_run_receipt(**payload)
    paths["receipt"] = tmp_path / "receipt.json"
    paths["receipt"].write_bytes(canonical_json_bytes(receipt))
    return candidate, native, receipt, paths


def _join_case(case):
    candidate, native, _, paths = case
    return join_run_receipt_path(
        candidate, receipt_path=paths["receipt"], native_runtime=native, outcome=_complete_outcome(),
        native_topology_path=paths["topology"], native_world_scope_path=paths["world_scope"],
    )


def test_new_projection_checks_then_removes_receipt_copies_and_reads_historical_schema(tmp_path):
    candidate = build_resolved_input_lock(_experiment(), _registry())
    completed = _completed_lock(_experiment(), _registry())
    document = completed.as_dict()
    binding = document["completion_evidence"]["receipt_binding"]
    legacy_native = document["native_runtime"]
    legacy_native.update(binding)
    legacy_native["receipt_binding"] = dict(binding)
    legacy_native["receipt_world_bindings"] = document["completion_evidence"]["world_scope"]["bindings"]
    historical = ResolvedInputLock(document, candidate.digest)
    assert historical.as_dict() == document  # Old v1 fields remain readable.
    # The opt-in preflight/normal unjoined-file role remains exact-seven-field
    # and must not silently acquire a new persisted joined-evidence reader.
    path = tmp_path / "historical.joined.json"
    path.write_bytes(canonical_json_bytes(document))
    with pytest.raises(InputLockError, match="document_schema_invalid"):
        load_resolved_input_lock_path(path)
    # A serialized projection cannot carry proof of an owner validator call.
    assert not compare_resolved_input_locks(historical, historical).comparable
    joined = join_run_receipt(
        historical, receipt=_receipt(candidate), native_runtime=legacy_native, outcome=_complete_outcome())
    projected = joined.as_dict()["native_runtime"]
    assert not (set(binding) | {"receipt_binding", "receipt_world_bindings"}) & set(projected)
    assert joined.digest == candidate.digest
    assert compare_resolved_input_locks(joined, joined).comparable
    assert legacy_native["receipt_binding"] == binding  # Caller is detached, not mutated.


def test_fully_shaped_synthetic_completion_claim_requires_owner_rejoin():
    completed = _completed_lock(_experiment(), _registry())
    forged = ResolvedInputLock(completed.as_dict(), completed.digest)
    assert _completion_evidence_is_structurally_complete(forged.document["completion_evidence"])
    assert compare_resolved_input_locks(forged, forged).differences == ("completion_evidence",)


@pytest.mark.parametrize("field,value", [
    ("host_boot_id", "other-boot"), ("incarnation_epoch", "99"), ("world_epoch", "99"),
    ("world_ids", ["world-1", "other-world"]), ("bindings", []),
])
def test_completion_structure_rejects_changed_world_identities(field, value):
    document = _completed_lock(_experiment(), _registry()).as_dict()
    document["completion_evidence"]["world_scope"][field] = value
    assert not _completion_evidence_is_structurally_complete(document["completion_evidence"])


@pytest.mark.parametrize("field,value", [
    ("host_boot_id", "other-boot"), ("incarnation_epoch", "99"), ("world_epoch", "99"),
    ("world_ids", ["world-1", "other-world"]),
])
def test_rehashed_receipt_cannot_change_native_world_identity(field, value):
    candidate = build_resolved_input_lock(_experiment(), _registry())
    payload = _receipt(candidate)["payload"]
    if field in {"host_boot_id", "incarnation_epoch"}:
        payload[field] = value
    elif field == "world_epoch":
        payload["execution_scope"]["epochs"]["world"] = value
    else:
        payload["execution_scope"]["world_ids"] = sorted(value)
    with pytest.raises(InputLockError, match="world_.*mismatch"):
        join_run_receipt(candidate, receipt=build_run_receipt(**payload),
                         native_runtime=_native(), outcome=_complete_outcome())


@pytest.mark.parametrize("kind", ["receipt", "topology", "world_scope"])
@pytest.mark.parametrize("damage", ["missing", "corrupt"])
def test_file_join_rejects_missing_or_corrupt_owner_artifacts(tmp_path, kind, damage):
    case = _receipt_case(tmp_path)
    path = case[3][kind]
    if damage == "missing":
        path.unlink()
    else:
        path.write_bytes(b"corrupt")
    with pytest.raises(InputLockError, match="(unreadable|artifact_mismatch)"):
        _join_case(case)


@pytest.mark.parametrize("kind", ["topology", "world_scope"])
def test_file_join_requires_claimed_artifact_paths(tmp_path, kind):
    candidate, native, _, paths = _receipt_case(tmp_path)
    kwargs = {"native_topology_path": paths["topology"],
              "native_world_scope_path": paths["world_scope"]}
    kwargs.pop("native_" + kind + "_path")
    with pytest.raises(InputLockError, match=kind + "_artifact_required"):
        join_run_receipt_path(candidate, receipt_path=paths["receipt"], native_runtime=native,
                              outcome=_complete_outcome(), **kwargs)


@pytest.mark.parametrize("field", ["realized_topology_digest", "topology_artifact_digest",
                                   "world_scope_artifact_digest"])
def test_file_join_rejects_changed_topology_or_scope_digest(tmp_path, field):
    case = _receipt_case(tmp_path)
    case[1][field] = "f" * 64
    with pytest.raises(InputLockError, match="(topology|world_scope)_.*mismatch"):
        _join_case(case)


@pytest.mark.parametrize("kind", ["topology", "world_scope"])
@pytest.mark.parametrize("field,value", [("media_type", "wrong"), ("retention_class", "evidence-short"),
                                       ("availability", "missing"), ("size", 1)])
def test_file_join_rejects_changed_artifact_metadata(tmp_path, kind, field, value):
    candidate, native, receipt, paths = case = _receipt_case(tmp_path)
    name = "runtime-cpu-scheduler-topology" if kind == "topology" else "runtime-world-scope-binding"
    artifact = next(a for a in receipt["payload"]["results"]["output_artifacts"] if a["name"] == name)
    artifact[field] = value
    paths["receipt"].write_bytes(canonical_json_bytes(build_run_receipt(**receipt["payload"])))
    with pytest.raises(InputLockError, match=kind + "_(binding|artifact)_mismatch"):
        _join_case(case)


@pytest.mark.parametrize("kind", ["topology", "world_scope"])
def test_rehashed_artifact_still_requires_native_identity(tmp_path, kind):
    _, native, receipt, paths = case = _receipt_case(tmp_path)
    document = json.loads(paths[kind].read_bytes())
    if kind == "topology":
        document["sha256"] = "f" * 64
    else:
        document["world_bindings"][0]["world_id"] = "other-world"
    raw = canonical_json_bytes(document)
    paths[kind].write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    native[kind + "_artifact_digest"] = digest
    name = "runtime-cpu-scheduler-topology" if kind == "topology" else "runtime-world-scope-binding"
    artifact = next(a for a in receipt["payload"]["results"]["output_artifacts"] if a["name"] == name)
    artifact.update(digest=digest, size=len(raw))
    paths["receipt"].write_bytes(canonical_json_bytes(build_run_receipt(**receipt["payload"])))
    with pytest.raises(InputLockError, match=kind + "_identity_mismatch"):
        _join_case(case)


@pytest.mark.parametrize("state", ["partial", "unknown", "failed_receipt"])
def test_partial_or_unknown_evidence_never_promotes_to_completed(state):
    candidate = build_resolved_input_lock(_experiment(), _registry())
    worlds = (WorldOutcome(0, WorldState.COMPLETED, True),)
    if state == "unknown":
        worlds += (WorldOutcome(1, WorldState.UNKNOWN_AFTER_FAULT, None, "fault"),)
    if state == "failed_receipt":
        outcome = _complete_outcome()
    else:
        outcome = build_batch_outcome(
            batch_generation_ref="g1", operation_ref="op1", operation="step",
            worlds=worlds, expected_world_indices=frozenset({0, 1}))
    receipt = _receipt(candidate)
    if state == "failed_receipt":
        receipt["payload"]["terminal_state"] = "failed"
        receipt = build_run_receipt(**receipt["payload"])
    joined = join_run_receipt(candidate, receipt=receipt, native_runtime=_native(), outcome=outcome)
    assert joined.status == "unknown"
    evidence = joined.as_dict()["completion_evidence"]
    assert not _completion_evidence_is_structurally_complete(evidence)
    assert not compare_resolved_input_locks(joined, joined).comparable


@pytest.mark.parametrize("change", ["receipt_digest", "input_digest"])
@pytest.mark.parametrize("file_bound", [False, True])
def test_join_rejects_receipt_and_input_digest_mismatch(tmp_path, change, file_bound):
    candidate, native, receipt, paths = _receipt_case(tmp_path)
    if change == "receipt_digest":
        receipt["payload_sha256"] = "f" * 64
    else:
        receipt["payload"]["inputs"]["artifacts"]["resolved_input_lock"] = "f" * 64
        receipt = build_run_receipt(**receipt["payload"])
    paths["receipt"].write_bytes(canonical_json_bytes(receipt))
    with pytest.raises(ValueError, match="(digest mismatch|receipt_input_binding_mismatch)"):
        if file_bound:
            _join_case((candidate, native, receipt, paths))
        else:
            join_run_receipt(candidate, receipt=receipt, native_runtime=native, outcome=_complete_outcome())


@pytest.mark.parametrize("location", ["top_level", "binding"])
@pytest.mark.parametrize("generation", ["0", "99"])
def test_stale_writer_generation_is_rejected(location, generation):
    candidate = build_resolved_input_lock(_experiment(), _registry())
    receipt = _receipt(candidate)
    native = _native()
    if location == "binding":
        native["receipt_binding"] = _completed_lock(
            _experiment(), _registry()).as_dict()["completion_evidence"]["receipt_binding"]
        native["receipt_binding"]["writer_generation"] = generation
    else:
        native["writer_generation"] = generation
    with pytest.raises(InputLockError, match="receipt_binding_mismatch"):
        join_run_receipt(candidate, receipt=receipt, native_runtime=native, outcome=_complete_outcome())


def test_stale_generation_drift_requires_fresh_owner_receipt_binding():
    candidate = build_resolved_input_lock(_experiment(), _registry())
    receipt = _receipt(candidate)
    native = _native()
    native["writer_generation"] = receipt["payload"]["writer_generation"]
    receipt["payload"]["writer_generation"] = str(int(native["writer_generation"]) + 1)
    receipt = build_run_receipt(**receipt["payload"])
    with pytest.raises(InputLockError, match="native_receipt_binding_mismatch:writer_generation"):
        join_run_receipt(candidate, receipt=receipt, native_runtime=native, outcome=_complete_outcome())
    native["writer_generation"] = receipt["payload"]["writer_generation"]
    assert join_run_receipt(candidate, receipt=receipt, native_runtime=native,
                            outcome=_complete_outcome()).status == "completed"


def test_mapping_and_file_join_each_validate_owner_receipt_once(tmp_path, monkeypatch):
    import python.experiment.resolved_input_lock as module

    candidate, native, receipt, _ = case = _receipt_case(tmp_path)
    calls = []
    original = module.validate_run_receipt_document

    def counted(value):
        calls.append(value)
        return original(value)

    monkeypatch.setattr(module, "validate_run_receipt_document", counted)
    direct = join_run_receipt(candidate, receipt=receipt, native_runtime=native, outcome=_complete_outcome())
    assert len(calls) == 1
    file_bound = _join_case(case)
    assert len(calls) == 2
    assert file_bound.as_dict() == direct.as_dict()
    assert compare_resolved_input_locks(file_bound, direct).comparable
    assert len(calls) == 2  # Comparison never reinterprets the receipt schema.


def test_native_topology_deduplicates_bytes_without_caching_across_calls(monkeypatch):
    from types import SimpleNamespace
    import python.experiment.resolved_input_lock as module

    topology = {"contract": "echelon_forge.cpu_scheduler_topology.v1", "nodes": ["fixture"]}
    raw = canonical_json_bytes({"topology": topology,
                                "sha256": hashlib.sha256(canonical_json_bytes(topology)).hexdigest()}).decode()
    result = SimpleNamespace(
        available=True, cpu_scheduler_topology_json=[raw, raw],
        evidence=SimpleNamespace(world_instances=[0, 1], resolved_manifest_sha256="1" * 64,
                                 executable_graph_sha256="2" * 64, evidence_sha256="3" * 64,
                                 host_mode="native_cpp"))
    original = module.json.loads
    calls = []

    def counted(value, *args, **kwargs):
        calls.append(value)
        return original(value, *args, **kwargs)

    monkeypatch.setattr(module.json, "loads", counted)
    assert project_native_composition_evidence(result)["realized_topology_digest"]
    assert len(calls) == 1
    result.cpu_scheduler_topology_json[1] = raw.replace('"sha256":"', '"sha256":"f')
    with pytest.raises(InputLockError, match="native_topology_identity_mismatch"):
        project_native_composition_evidence(result)
    result.cpu_scheduler_topology_json = [raw]
    with pytest.raises(InputLockError, match="native_topology_scope_incomplete"):
        project_native_composition_evidence(result)
