"""Held target service boundaries are explicit, not executable owner claims."""

import subprocess
import sys
from pathlib import Path
from typing import Literal, get_args, get_origin, get_type_hints

import pytest

from echelon_forge_sdk.contracts import consumer_services
from echelon_forge_sdk.contracts.consumer_capabilities import (
    ConsumerCapabilityFamily,
    ConsumerCapabilityRefusal,
    ConsumerCapabilityStatus,
    ConsumerDeploymentMode,
    consumer_capability_family,
    negotiate_detached_identity_capability,
)
from echelon_forge_sdk.contracts.runtime_identity_projection import DIGEST_PROFILE, SCHEMA_VERSION


def test_every_domain_service_concern_is_tied_to_the_canonical_family():
    families = set()
    for name in consumer_services.__all__:
        if name in {"HeldServiceEndpoint", "DetachedIdentityReader"}:
            continue
        boundary = getattr(consumer_services, name)
        annotations = get_type_hints(boundary)
        family_type = annotations.pop("family")
        assert get_origin(family_type) is Literal
        (family,) = get_args(family_type)
        assert isinstance(family, ConsumerCapabilityFamily)
        assert family not in families
        families.add(family)
        disposition = consumer_capability_family(family)
        # Qualified sub-slices never turn the full family into a callable API.
        assert disposition.status is ConsumerCapabilityStatus.HELD
        assert disposition.held_reason

        assert annotations
        for endpoint_name, endpoint_type in annotations.items():
            assert endpoint_type is consumer_services.HeldServiceEndpoint
            assert not hasattr(boundary, endpoint_name)
        with pytest.raises(TypeError):
            boundary()
        with pytest.raises(TypeError):
            isinstance(object(), boundary)
    # Platform discovery and consumer session lifecycle are shared foundation
    # concerns, not duplicated in the domain-service layer.
    assert families == set(ConsumerCapabilityFamily) - {
        ConsumerCapabilityFamily.PLATFORM_DISCOVERY,
        ConsumerCapabilityFamily.SESSION_LIFECYCLE,
    }


def test_unqualified_endpoint_type_cannot_be_constructed_or_invoked():
    with pytest.raises(TypeError, match="no qualified invocation contract"):
        consumer_services.HeldServiceEndpoint()
    with pytest.raises(TypeError):
        consumer_services.DetachedIdentityReader()


@pytest.mark.parametrize("family", tuple(ConsumerCapabilityFamily))
def test_catalog_cannot_route_an_unqualified_service_operation(family):
    with pytest.raises(ConsumerCapabilityRefusal):
        negotiate_detached_identity_capability(
            family=family,
            operation="held_service_invocation",
            mode=ConsumerDeploymentMode.OFFLINE,
            kind="runtime_identity_128",
            schema_version=SCHEMA_VERSION,
            digest_profile=DIGEST_PROFILE,
        )



def test_unqualified_concerns_remain_distinct():
    # Guard the architecture's critical separations, not future method
    # spellings or an invented payload syntax.
    assert {
        "generate_plan_compile", "configure_materialize_admitted_instance",
    } <= get_type_hints(consumer_services.WorldAuthoringBoundary).keys()
    assert {
        "read_observation", "read_organization_information", "read_admitted_truth",
        "read_spectator_presentation", "read_admitted_diagnostics",
    } <= get_type_hints(consumer_services.InformationViewsBoundary).keys()
    assert {
        "admit_bind_select_policy_resource", "attach_external_policy_or_human_participant",
        "read_admitted_observation_decision_context", "submit_typed_decision_proposal",
        "exchange_admitted_messages",
    } <= get_type_hints(consumer_services.AgencyPolicyTaskingBoundary).keys()
    assert {
        "resolve_exact_owner_version_pin_variant", "evaluate_rights_access_and_admission",
        "acquire_verify_immutable_bytes", "transfer_bulk_chunks",
    } <= get_type_hints(consumer_services.ResourcesContentBoundary).keys()
    assert {
        "read_coherent_snapshot_with_source_cursor", "subscribe_lifecycle_and_events",
        "subscribe_state_deltas_and_tombstones", "subscribe_telemetry",
        "resume_reconnect_or_resynchronize",
    } <= get_type_hints(consumer_services.SnapshotEventsStreamingBoundary).keys()
    assert {
        "checkpoint_save", "restore", "fork_branch",
        "validate_composition_resource_policy_closure",
    } <= get_type_hints(consumer_services.StateTransferBoundary).keys()
    assert {
        "read_recorded_snapshots_events_provenance", "seek_time_align_compare",
        "request_qualified_replay", "request_admitted_branch",
    } <= get_type_hints(consumer_services.ReplayOfflineBoundary).keys()
    assert "read" not in get_type_hints(consumer_services.ReplayOfflineBoundary)
    assert {
        "resolve_input_lock_configs_seeds", "submit_runs_and_jobs",
        "verify_run_receipt_and_provenance_bindings",
    } <= get_type_hints(consumer_services.ExperimentResearchBoundary).keys()
    assert {
        "select_expected_vectorized_world_member_scope",
        "inspect_per_member_and_aggregate_outcomes",
        "negotiate_host_device_views_lifetime_ownership",
    } <= get_type_hints(consumer_services.BatchLearningBoundary).keys()


def test_boundary_import_is_isolated_and_engine_independent(tmp_path):
    root = Path(__file__).resolve().parents[3]
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", """
import sys
from pathlib import Path
root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root))
path = tuple(sys.path)
initial = frozenset(sys.modules)
from echelon_forge_sdk.contracts import consumer_services
from typing import get_type_hints
for name in consumer_services.__all__:
    get_type_hints(getattr(consumer_services, name))
assert tuple(sys.path) == path
for name, module in sys.modules.items():
    if name == "echelon_forge_sdk" or name.startswith("echelon_forge_sdk."):
        assert name == "echelon_forge_sdk" or name.startswith(("echelon_forge_sdk.contracts", "echelon_forge_sdk.composition")), name
        assert Path(module.__file__).resolve().is_relative_to(root)
    elif name not in initial:
        assert name.split(".", 1)[0] in sys.stdlib_module_names, name
        location = getattr(module, "__file__", None)
        assert location is None or not Path(location).resolve().is_relative_to(root)
""", str(root)],
        cwd=tmp_path, capture_output=True, check=False, timeout=30,
    )
    assert result.returncode == 0, result.stderr
