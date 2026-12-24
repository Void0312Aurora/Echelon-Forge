from __future__ import annotations

import ast
import json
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
        "tests/scenario/test_environment_generator_identity_profile.py",
        "tests/scenario/test_serialized_resource_ingestion.py",
        "tests/content/test_module_reference_index.py",
        "tests/tools/test_resource_byte_verification.py",
        "tests/tools/test_resource_confinement_owners.py",
        "tests/tools/test_verified_resource_snapshot.py",
        "tests/training/test_ground_fixture_resources.py",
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
        "tests/architecture/runtime_contracts/test_consumer_capabilities.py",
        "tests/architecture/runtime_contracts/test_consumer_client_transport.py",
        "tests/architecture/runtime_contracts/test_consumer_sdk_namespace.py",
        "tests/architecture/runtime_contracts/test_consumer_host_contract.py",
        "tests/architecture/runtime_contracts/test_consumer_service_boundaries.py",
        "tests/architecture/runtime_contracts/test_runtime_identity_offline_consumer.py",
        "tests/runtime/bindings/test_consumer_room_service.py",
        "tests/runtime/bindings/test_consumer_record_service.py",
        "tests/runtime/bindings/test_embedded_consumer_host.py",
        "tests/runtime/bindings/test_embedded_consumer_client.py",
        "tests/runtime/bindings/test_multi_service_consumer_host.py",
        "tests/runtime/bindings/test_installed_consumer_owner_probe.py",
        "tests/architecture/runtime_contracts/test_consumer_read_operations_contract.py",
        "tests/runtime/bindings/test_consumer_read_operations.py",
        "tests/architecture/runtime_contracts/test_consumer_authoring_resources.py",
        "tests/runtime/bindings/test_selected_authoring_resource_services.py",
        "tests/experiment/test_consumer_evidence.py",
        "tests/architecture/runtime_contracts/test_consumer_read_journal_contract.py",
        "tests/runtime/bindings/test_consumer_read_journal.py",
        "tests/runtime/bindings/test_consumer_sdk_read_recovery.py",
        "tests/architecture/runtime_contracts/test_consumer_prebound_authoring.py",
        "tests/runtime/bindings/test_prebound_prefab_consumer_authoring.py",
        "tests/experiment/test_consumer_history.py",
        "tests/scenario/test_consumer_environment_projection.py",
        "tests/runtime/bindings/test_scoped_consumer_host.py",
        "tests/architecture/runtime_contracts/test_consumer_latest_publication_contract.py",
        "tests/runtime/bindings/test_consumer_latest_publication.py",
        "tests/architecture/runtime_contracts/test_consumer_checkpoint_contract.py",
        "tests/runtime/bindings/test_consumer_checkpoint_evidence.py",
        "tests/architecture/runtime_contracts/test_consumer_process_contract.py",
        "tests/runtime/bindings/test_consumer_process_owner.py",
        "tests/architecture/runtime_contracts/test_consumer_completion_contract.py",
        "tests/runtime/bindings/test_consumer_completion_status.py",
        "tests/architecture/runtime_contracts/test_consumer_sampled_publication_contract.py",
        "tests/runtime/bindings/test_consumer_sampled_publication.py",
        "tests/runtime/bindings/test_consumer_bulk_tls_owner.py",
        "tests/runtime/bindings/test_consumer_admitted_room_step.py",
        "tests/architecture/runtime_contracts/test_consumer_record_journal_contract.py",
        "tests/runtime/bindings/test_consumer_record_journal.py",
        "tests/runtime/bindings/test_consumer_record_history.py",
        "tests/runtime/bindings/test_consumer_scoped_tls.py",
        "tests/architecture/runtime_contracts/test_consumer_batch_contract.py",
        "tests/runtime/bindings/test_consumer_batch.py",
        "tests/architecture/runtime_contracts/test_consumer_time_contract.py",
        "tests/runtime/bindings/test_consumer_selected_time.py",
        "tests/architecture/runtime_contracts/test_consumer_agency_contract.py",
        "tests/runtime/bindings/test_consumer_agency_admission.py",
        "tests/architecture/runtime_contracts/test_consumer_durable_steps_contract.py",
        "tests/runtime/bindings/test_consumer_durable_room_step.py",
        "tests/runtime/bindings/test_consumer_operation_owner_integration.py",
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
        ("build-and-test", None),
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


def test_authoring_wheel_consumer_is_selected_after_install_on_both_platforms() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    workflow = (repo_root / ".github/workflows/ci-smoke.yml").read_text(encoding="utf-8")
    for job, next_job in (
        ("windows-wheel-qualification", "windows-qualification"),
        ("build-and-test", None),
    ):
        job_source = workflow.split(f"\n  {job}:\n", 1)[1]
        if next_job is not None:
            job_source = job_source.split(f"\n  {next_job}:\n", 1)[0]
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


def test_both_platform_wheels_build_the_verified_extracted_source_archive() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    workflow = (repo_root / ".github/workflows/ci-smoke.yml").read_text(encoding="utf-8")
    for job, next_job in (
        ("windows-wheel-qualification", "windows-qualification"),
        ("build-and-test", None),
    ):
        source = workflow.split(f"\n  {job}:\n", 1)[1]
        if next_job:
            source = source.split(f"\n  {next_job}:\n", 1)[0]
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
        assert "consumer_sdk_distribution_probe build" in source
        assert "consumer_sdk_distribution_probe verify-pair" in source
        assert "consumer_sdk_distribution_probe qualify-install" in source
        assert "consumer-sdk-distribution.json" in source
        assert "consumer-sdk-wheel-pair.json" in source
        assert "consumer-sdk-install-lifecycle.json" in source
        assert "tests/runtime/bindings/installed_consumer_owner_probe.py" in source
        assert "installed-embedded-owner-adoption.json" in source
        assert "--sdk-wheel" in source and "--sdk-receipt" in source
        assert "pip check" in source


def test_source_archive_producer_covers_all_consumer_dispatch_scopes() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    workflow = (repo_root / ".github/workflows/ci-smoke.yml").read_text(encoding="utf-8")
    source = workflow.split("\n  source-archive:\n", 1)[1].split("\n  fast:\n", 1)[0]
    for scope in ("all", "windows-qualification", "kernel-and-configured-tests", "linux-release"):
        selected = selected_jobs(scope)
        assert "source-archive" in selected
        assert {"windows-wheel-qualification", "build-and-test"}.intersection(selected)
    assert "tests.architecture.build_system.sdist_wheel_stage" in source
    assert "actions/upload-artifact@v4" in source
    assert "name: verified-source-archive" in source
    assert "cmo-sdist/archive/*.tar.gz" in source
    assert "cmo-sdist/source-archive-receipt.json" in source
