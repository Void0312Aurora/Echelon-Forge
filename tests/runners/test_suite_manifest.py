from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

from tools.runners.ci_impact import selected_jobs

from python.testing.suite_manifest import (
    load_contract_suite_manifest,
    load_pytest_suite_manifest,
    resolve_pytest_entry,
)


def _write_manifest(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_pytest_manifest_preserves_nodeid_and_tracks_missing_entries(
    tmp_path: Path,
) -> None:
    existing = tmp_path / "tests" / "test_example.py"
    existing.parent.mkdir(parents=True)
    existing.write_text("def test_example():\n  assert True\n", encoding="utf-8")
    manifest_path = tmp_path / "suite.json"
    _write_manifest(
        manifest_path,
        {
            "name": "focused",
            "paths": [
                "tests/test_example.py::TestExample::test_case[param]",
                "tests/test_missing.py::test_missing",
            ],
        },
    )

    manifest = load_pytest_suite_manifest(manifest_path, tmp_path)

    assert manifest.name == "focused"
    assert manifest.entries[0].resolved == (f"{existing}::TestExample::test_case[param]")
    assert manifest.entries[0].check_path == str(existing)
    assert [entry.raw for entry in manifest.missing_entries] == [
        "tests/test_missing.py::test_missing"
    ]


def test_pytest_entry_rejects_empty_nodeid_suffix(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="node ID suffix must be non-empty"):
        resolve_pytest_entry("tests/test_example.py::", tmp_path)


@pytest.mark.parametrize("invalid_entry", [None, 7, {"path": "tests/test.py"}])
def test_pytest_manifest_rejects_non_string_entries(
    tmp_path: Path,
    invalid_entry: object,
) -> None:
    manifest_path = tmp_path / "suite.json"
    _write_manifest(manifest_path, {"paths": [invalid_entry]})

    with pytest.raises(TypeError, match="pytest suite path entries must be strings"):
        load_pytest_suite_manifest(manifest_path, tmp_path)


@pytest.mark.parametrize("key", ["specs", "paths"])
def test_contract_manifest_resolves_repo_relative_entries(
    tmp_path: Path,
    key: str,
) -> None:
    manifest_path = tmp_path / "contract_suite.json"
    _write_manifest(
        manifest_path,
        {key: ["tests/contracts/unit/example.json"]},
    )

    manifest = load_contract_suite_manifest(manifest_path, tmp_path)

    assert [entry.resolved for entry in manifest.entries] == [
        str(tmp_path / "tests" / "contracts" / "unit" / "example.json")
    ]


@pytest.mark.parametrize("loader,key", [(load_pytest_suite_manifest, "paths"), (load_contract_suite_manifest, "specs")])
def test_empty_suite_is_rejected(tmp_path: Path, loader, key: str) -> None:
    manifest = tmp_path / "empty.json"
    _write_manifest(manifest, {key: []})
    with pytest.raises(ValueError, match="no non-empty"):
        loader(manifest, tmp_path)


def test_authoring_qualification_selects_maintained_owner_checks_on_both_platforms() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    suite_path = "tests/smoke/ci_authoring_qualification_suite.json"
    manifest = load_pytest_suite_manifest(repo_root / suite_path, repo_root)
    required = {
        "tests/experiment/test_matrix_authoring.py",
        "tests/scenario/test_prefab_source_bookkeeping.py",
        "tests/scenario/test_world_resource_bundle.py",
        "tests/scenario/test_environment_composition.py",
        "tests/scenario/test_world_group_prefabs.py",
        "tests/scenario/test_world_prefab_assembly.py",
        "tests/scenario/test_world_resource_publication.py",
        "tests/scenario/test_environment_generator_identity_profile.py",
        "tests/scenario/test_serialized_resource_ingestion.py",
        "tests/content/test_module_reference_index.py",
        "tests/tools/test_resource_byte_verification.py",
        "tests/tools/test_resource_confinement_owners.py",
        "tests/tools/test_verified_resource_snapshot.py",
        "tests/training/test_ground_fixture_resources.py",
        "tests/training/test_sb3_checkpoint_resources.py",
        "tests/scenario/test_eastern_plain_owner_data.py",
        "tests/scenario/test_eastern_plain_infantry_fixture.py",
        "tests/training/test_ground_overlay_source_digest.py",
        "tests/training/test_ground_infantry_native_probe.py",
        "tests/runtime/ground/test_ground_infantry_native_unit.py",
        "tests/runtime/mission/test_leader_tasking_runtime.py",
        "tests/world_batch/test_world_batch_vec_env_adapter_surface.py",
        "tests/viz/test_asset_registry.py",
        "tests/content/test_assembly_reference_binding.py",
        "tests/content/test_authored_record_query.py",
        "tests/content/test_unit_loadout.py",
        "tests/architecture/mechanisms/test_ports.py",
        "tests/architecture/mechanisms/test_reference_physics.py",
        "tests/architecture/mechanisms/test_room_temperature_readout_contract.py",
        "tests/architecture/mechanisms/test_room_temperature_report.py",
        "tests/architecture/mechanisms/test_room_temperature_recording.py",
        "tests/architecture/mechanisms/test_room_temperature_artifact.py",
        "tests/architecture/tasking_contracts/test_policy_checkpoint_static_bytes.py",
        "tests/architecture/tasking_contracts/test_policy_checkpoint_resource.py",
        "tests/architecture/runtime_contracts/test_runtime_identity_projection.py",
        "tests/architecture/runtime_contracts/test_runtime_identity_artifacts.py",
        "tests/runtime/bindings/test_runtime_public_owner_identity.py",
        "tests/runtime/air_combat/test_air_demo_loadout_owner.py",
        "tests/runtime/bindings/test_unit_catalog_admission.py",
        "tests/runtime/air/test_air_scripted_execution.py",
        "tests/runtime/tasking/test_decision_runtime_cross_domain.py",
        "tests/runtime/tasking/test_air_input_replay.py",
        "tests/runtime/tasking/test_air_policy_checkpoint_resource_adoption.py",
        "tests/runtime/tasking/test_air_policy_continuation.py",
        "tests/runtime/tasking/test_joint_continuation.py",
        "tests/runtime/tasking/test_command_link_lifecycle.py",
        "tests/runtime/tasking/test_joint_scripted_coordination.py",
        "tests/runtime/tasking/test_joint_agency_lifecycle.py",
        "tests/runtime/simulation/test_joint_air_tasking.py",
        "tests/runtime/simulation/test_joint_host_link.py",
        "tests/runtime/facade/test_runtime_facade_native_branch.py",
        "tests/runtime/facade/test_observation_publication.py",
        "tests/content/test_presentation_resource.py",
        "tests/content/test_presentation_resource_authoring.py",
        "tests/architecture/mechanisms/test_ground_effects_qualification.py",
        "tests/scenario/test_shared_scenario_helpers.py",
        "tests/scenario/test_force_package.py",
        "tests/scenario/test_force_package_csg_adapter.py",
        "tests/scenario/test_csg_group_composition.py",
    }
    assert not manifest.missing_entries
    entries = [entry.raw for entry in manifest.entries]
    assert len(entries) == len(set(entries))
    assert required <= set(entries)

    workflow = (repo_root / ".github/workflows/ci-smoke.yml").read_text(encoding="utf-8")
    # Each actual hosted lane owns an executable command, rather than a path
    # mentioned only by an artifact name, comment, or a different workflow.
    for job, next_job in (
        ("windows-native-qualification", "windows-wheel-qualification"),
        ("linux-native-release", "linux-wheel-release"),
    ):
        job_source = workflow.split(f"\n  {job}:\n", 1)[1]
        if next_job is not None:
            job_source = job_source.split(f"\n  {next_job}:\n", 1)[0]
        step = job_source.split("      - name: Run maintained authoring qualification\n", 1)[1]
        step = step.split("      - name:", 1)[0]
        assert "tools/runners/run_pytest_suite.py" in step
        assert f"--suite {suite_path}" in step
        assert "--junitxml=verification-results/authoring-qualification.xml" in step
        assert "ef_environment_fixture_data_probe" in job_source.split(step, 1)[0]


def test_public_native_owner_identity_is_selected_only_in_shared_qualification() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    identity_path = "tests/runtime/bindings/test_runtime_public_owner_identity.py"
    physics_path = "tests/runtime/bindings/test_reference_physics_facade_bindings.py"
    authoring = load_pytest_suite_manifest(
        repo_root / "tests/smoke/ci_authoring_qualification_suite.json", repo_root
    )
    smoke = load_pytest_suite_manifest(
        repo_root / "tests/smoke/ci_smoke_suite.json", repo_root
    )

    # Compare resolved paths so an overlapping directory/file/node-ID selector
    # (or differently spelled path) cannot re-execute these cases on Linux.
    case_files = [(repo_root / path).resolve() for path in (identity_path, physics_path)]
    for manifest, selected_path in ((authoring, identity_path), (smoke, physics_path)):
        selectors = []
        for entry in manifest.entries:
            check_path = Path(entry.check_path).resolve()
            if any(check_path == path or check_path in path.parents for path in case_files):
                selectors.append(entry.raw)
        assert selectors == [selected_path]

    required_cases = {
        "test_public_runtime_room_identity_checks_actual_admitted_source",
        "test_selected_native_room_episode_request_result_exact_publication",
        "test_selected_native_room_episode_refuses_other_sources_and_retired_scope",
        "test_selected_native_room_episode_failed_step_cannot_publish_result",
    }

    def function_names(path: str) -> list[str]:
        tree = ast.parse((repo_root / path).read_text(encoding="utf-8"))
        return [node.name for node in tree.body if isinstance(node, ast.FunctionDef)]

    identity_definitions = function_names(identity_path)
    assert all(identity_definitions.count(case) == 1 for case in required_cases)
    assert required_cases.isdisjoint(function_names(physics_path))


def test_trained_sb3_consumer_is_separate_from_light_resource_owner_tests() -> None:
    root = Path(__file__).resolve().parents[2]
    authoring = load_pytest_suite_manifest(root / "tests/smoke/ci_authoring_qualification_suite.json", root)
    smoke = load_pytest_suite_manifest(root / "tests/smoke/ci_smoke_suite.json", root)
    light = "tests/training/test_sb3_checkpoint_resources.py"
    trained = "tests/training/test_sb3_checkpoint_loading.py"
    assert light in [entry.raw for entry in authoring.entries]
    assert trained not in [entry.raw for entry in authoring.entries]
    assert trained not in [entry.raw for entry in smoke.entries]
    workflow = (root / ".github/workflows/ci-smoke.yml").read_text(encoding="utf-8")
    for job, consumer in (("linux-native-release", trained),
                          ("linux-wheel-release", "tests/runtime/bindings/sb3_policy_install_probe.py")):
        source = _smoke_job(workflow, job)
        step, = [part for part in source.split("- name:") if consumer in part]
        assert "github.event_name == 'schedule'" in step and "github.event_name == 'workflow_dispatch'" in step
        assert "pip install torch" in step and "stable-baselines3" in step
        if job == "linux-wheel-release":
            assert "-I" in step and "--wheel" in step and "build-workshop" not in step


def _smoke_job(workflow: str, job: str) -> str:
    # Select by job id, not its neighbours or the wording of step labels.
    body = workflow.split(f"\n  {job}:\n", 1)[1]
    return re.split(r"^  [\w-]+:", body, maxsplit=1, flags=re.MULTILINE)[0]


def test_authoring_wheel_consumer_is_selected_after_install_on_both_platforms() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    workflow = (repo_root / ".github/workflows/ci-smoke.yml").read_text(encoding="utf-8")
    for job in ("windows-wheel-qualification", "linux-wheel-release"):
        job_source = _smoke_job(workflow, job)
        invoke = job_source.split("tests/architecture/composition/authoring_owner_consumer.py", 1)
        assert len(invoke) == 2
        assert "pip install --no-deps" in invoke[0]
        assert "--manifest --matrix air_combat" in invoke[0]
        assert "--manifest --matrix cooperative_flight" in invoke[0]
        # Compare installed/wheel bytes with the verified archive extraction,
        # never an OS-converted working checkout (for example CRLF on Windows).
        source_argument = '"$env:CMO_SDIST_ROOT"' if job == "windows-wheel-qualification" else '"$CMO_SDIST_ROOT"'
        assert invoke[1].startswith(f'" {source_argument} ')
        assert "--wheel" in invoke[1]
        assert "installed-authoring-qualification.json" in invoke[1]
        assert "actions/upload-artifact@v4" in invoke[1]
        # Native-only probes must run before optional packages; order within a group is irrelevant.
        commands = invoke[1].replace("\\\n", " ").splitlines()
        extras, = [i for i, line in enumerate(commands) if "numpy" in line and "gymnasium" in line]
        for probe in ("unit_catalog", "ship_motion", "event_history", "air_policy"):
            (index, cmd), = [(i, line) for i, line in enumerate(commands) if f"/{probe}_install_probe.py" in line]
            assert (index > extras) == (probe == "air_policy")
            assert "--wheel" in cmd and "-I" in cmd and "-B" in cmd



def test_both_platform_wheels_build_the_verified_extracted_source_archive() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    workflow = (repo_root / ".github/workflows/ci-smoke.yml").read_text(encoding="utf-8")
    for job in ("windows-wheel-qualification", "linux-wheel-release"):
        source = _smoke_job(workflow, job)
        dependencies = source.split("    needs: [", 1)[1].split("]", 1)[0]
        assert "source-archive" in {item.strip() for item in dependencies.split(",")}
        assert "actions/download-artifact@v4" in source
        assert "name: verified-source-archive" in source
        assert "tests.architecture.build_system.sdist_wheel_stage" in source
        assert "--source-receipt" in source
        assert "sdist-source-only-composition.json" in source
        assert "sdist-kernel-consumer.xml" in source
        assert "pip wheel . " not in source
        build = source.split("pip wheel ", 1)[1].splitlines()[0]
        assert "CMO_SDIST_ROOT" in build
        assert "--source-archive" in source
        assert "tests/architecture/build_system/source_only_sdist_probe.py" in source
        assert "wheel-installed-common-composition.json" in source


def test_source_archive_producer_covers_all_consumer_dispatch_scopes() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    workflow = (repo_root / ".github/workflows/ci-smoke.yml").read_text(encoding="utf-8")
    source = workflow.split("\n  source-archive:\n", 1)[1].split("\n  fast:\n", 1)[0]
    for scope in ("all", "windows-qualification", "kernel-and-configured-tests", "linux-release"):
        selected = selected_jobs(scope)
        assert "source-archive" in selected
        assert {"windows-wheel-qualification", "linux-wheel-release"}.intersection(selected)
    assert "tests.architecture.build_system.sdist_wheel_stage" in source
    assert "actions/upload-artifact@v4" in source
    assert "name: verified-source-archive" in source
    assert "cmo-sdist/archive/*.tar.gz" in source
    assert "cmo-sdist/source-archive-receipt.json" in source
