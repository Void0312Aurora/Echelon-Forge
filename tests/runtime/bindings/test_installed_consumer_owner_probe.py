"""Real owner path plus negative exact archive selections used by installed CI."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path
import tarfile

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from tests.runtime.bindings import consumer_neutral_owner_fixtures as fixtures  # noqa: E402
from tests.runtime.bindings import consumer_passive_owner_fixtures as passive_fixtures  # noqa: E402
from tests.runtime.bindings.installed_consumer_owner_probe import (  # noqa: E402
    _PLAN, _plan_bytes, exercise_owner_adoption, exercise_extended_owner_adoption, exercise_round6_owner_adoption,
    exercise_round7_owner_adoption, exercise_round8_owner_adoption,
)


def test_same_neutral_adoption_driver_exercises_actual_owners_from_checkout():
    result = exercise_owner_adoption(fixtures, fixtures.PLAN_PATH)
    assert result["actual_selected_room_read"] == result["actual_selected_record_read"] == "passed"
    assert result["actual_cross_host_owner_entry_fence"] == "passed"
    assert result["actual_cross_host_owner_attachment_capacity"] == "passed"
    assert result["general_host_or_write_authority_qualified"] is False


@pytest.mark.parametrize("kind", ["valid", "duplicate", "symlink", "missing", "wrong-pin"])
def test_neutral_plan_source_archive_requires_exact_regular_unique_selected_bytes(tmp_path: Path, kind: str):
    path = tmp_path / "source.tar.gz"
    raw = b'{"selected": true}'
    name = "cmo-0.2.0/" + _PLAN
    with tarfile.open(path, "w:gz") as archive:
        if kind != "missing":
            info = tarfile.TarInfo(name)
            if kind == "symlink":
                info.type = tarfile.SYMTYPE
                info.linkname = "another.json"
                archive.addfile(info)
            else:
                info.size = len(raw)
                archive.addfile(info, io.BytesIO(raw))
                if kind == "duplicate":
                    archive.addfile(info, io.BytesIO(raw))
    pin = "0" * 64 if kind == "wrong-pin" else hashlib.sha256(path.read_bytes()).hexdigest()
    if kind == "valid":
        assert _plan_bytes(path, pin) == raw
    else:
        with pytest.raises(ValueError):
            _plan_bytes(path, pin)


def test_same_extended_adoption_driver_exercises_actual_passive_owners(tmp_path):
    result = exercise_extended_owner_adoption(passive_fixtures, tmp_path)
    assert result["retained_local_read_attempts"] == result["exact_prebound_selection_inventory"] == "passed"
    assert result["actual_inline_scenario_inspection"] == result["actual_selected_presentation_resource"] == "passed"
    assert result["actual_input_lock_artifact_read"] == result["actual_recorded_trace_manifest_read"] == "passed"
    assert result["actual_bounded_experiment_evidence"] == result["actual_local_host_lifecycle_fence"] == "passed"
    assert result["actual_execution_or_materialization_qualified"] is False


def test_round6_adoption_integrates_actual_closure_history_and_durable_read(tmp_path):
    result = exercise_round6_owner_adoption(passive_fixtures, tmp_path)
    assert result["actual_prebound_prefab_source_closure"] == "passed"
    assert result["actual_recorded_reference_history"] == "passed"
    assert result["actual_static_environment_projection"] == "passed"
    assert result["durable_local_read_metadata_reopen"] == "passed"
    assert result["historical_result_or_live_owner_reopened"] is False


def test_round7_adoption_integrates_actual_scope_publication_and_checkpoint():
    result = exercise_round7_owner_adoption(fixtures, fixtures.PLAN_PATH)
    assert result["actual_same_contract_scopes_and_local_revocation"] == "passed"
    assert result["actual_latest_publication_cursor_and_gap"] == "passed"
    assert result["actual_selected_checkpoint_metadata"] == "passed"
    assert result["general_session_authority_stream_or_restore_qualified"] is False


def test_round8_actual_owner_adoption(tmp_path):
    result = exercise_round8_owner_adoption(fixtures, fixtures.PLAN_PATH, tmp_path)
    assert result["actual_native_selected_completion_status"] == "passed"
    assert result["actual_owner_sampled_publication_retention"] == "passed"
    assert result["actual_owner_checkpoint_metadata_artifact"] == "passed"
    assert result["native_admission_reliable_events_or_restore_qualified"] is False


def test_actual_tls_adoption_driver():
    from tests.runtime.bindings.consumer_process_probe import exercise_tls
    evidence = exercise_tls()
    assert evidence["actual_selected_mutual_tls_route"] == "passed"
    assert evidence["general_remote_host_qualified"] is False



def test_actual_scoped_tls_adoption_driver():
    from tests.runtime.bindings.consumer_process_probe import exercise_scoped_tls

    evidence = exercise_scoped_tls()
    assert evidence["actual_scoped_tls_principal_admission"] == "passed"
    assert evidence["actual_scoped_tls_revocation_and_quota"] == "passed"
    assert evidence["general_remote_host_qualified"] is False



def test_round9_actual_owner_adoption(tmp_path):
    from tests.runtime.bindings.installed_consumer_owner_probe import exercise_round9_owner_adoption

    result = exercise_round9_owner_adoption(fixtures, fixtures.PLAN_PATH, tmp_path)
    assert result["actual_native_pre_effect_admission_and_retained_result"] == "passed"
    assert result["actual_coherent_record_snapshot_commit_cursor"] == "passed"
    assert result["actual_checkpoint_text_state_import_and_commit"] == "passed"
    assert result["general_native_execution_event_stream_or_world_restore_qualified"] is False


def test_round10_actual_batch_adoption(tmp_path):
    from tests.runtime.bindings.installed_consumer_owner_probe import exercise_round10_batch_adoption

    result = exercise_round10_batch_adoption(fixtures, fixtures.PLAN_PATH, tmp_path)
    assert result["actual_selected_multi_world_cpu_batch"] == "passed"
    assert result["actual_batch_member_retirement_and_owned_buffer"] == "passed"
    assert result["general_device_batch_execution_or_learning_qualified"] is False


def test_round10_actual_agency_adoption():
    from tests.runtime.bindings.installed_consumer_owner_probe import exercise_round10_agency_adoption

    result = exercise_round10_agency_adoption(fixtures)
    assert result["actual_scoped_agency_member_admission"] == "passed"
    assert result["actual_agency_retirement_and_surviving_scope"] == "passed"


def test_round10_actual_durable_operation_and_time_adoption(tmp_path):
    from tests.runtime.bindings.installed_consumer_owner_probe import exercise_round10_operation_adoption

    result = exercise_round10_operation_adoption(fixtures, fixtures.PLAN_PATH, tmp_path)
    assert result["actual_durable_admission_terminal_ordering"] == "passed"
    assert result["actual_time_control_shared_native_reservation"] == "passed"


def test_round10_actual_record_history_adoption(tmp_path):
    from tests.runtime.bindings.installed_consumer_owner_probe import exercise_round10_record_history_adoption

    result = exercise_round10_record_history_adoption(fixtures, tmp_path)
    assert result["actual_neutral_record_durable_commit_history"] == "passed"
    assert result["actual_record_history_retirement"] == "passed"
    assert result["general_native_durable_event_stream_or_restore_qualified"] is False


def test_actual_byte_bounded_record_history_adoption(tmp_path):
    from tests.runtime.bindings.installed_consumer_owner_probe import exercise_byte_bounded_record_history_adoption

    result = exercise_byte_bounded_record_history_adoption(fixtures, tmp_path)
    assert result["actual_byte_bounded_record_history"] == "passed"
    assert result["actual_acknowledged_record_delivery"] == "passed"
    assert result["actual_durable_record_delivery_checkpoint"] == "passed"
    assert result["actual_live_record_delivery_checkpoint_resume"] == "passed"
