"""Actual neutral record owner consumption, independently of the room reader."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402

from echelon_forge_sdk.contracts.consumer_capabilities import (  # noqa: E402
    ConsumerCapabilityFamily,
    ConsumerDeploymentMode,
)
from echelon_forge_sdk.contracts.consumer_host import (  # noqa: E402
    ConsumerRefusal,
    ConsumerRefusalReason,
    SelectedReadService,
)
from python.simulation.consumer_record import NeutralTextRecordConsumerService  # noqa: E402
from python.simulation.neutral_record_transfer import (  # noqa: E402
    NEUTRAL_TEXT_RECORD_ARTIFACT,
    NEUTRAL_TEXT_RECORD_CONTRACT_REF,
    NEUTRAL_TEXT_RECORD_CONTRACT_VERSION,
    NeutralRecordTransferError,
    NeutralTextRecordReading,
    read_world_record,
    record_world_text,
)
from tests.runtime.bindings.test_neutral_record_transfer import (  # noqa: E402
    _branch_record,
    _endpoint,
    _pin,
    _selection,
    _source,
)


def _service(world, endpoint) -> NeutralTextRecordConsumerService:
    return NeutralTextRecordConsumerService(
        world, endpoint,
        contract_ref=NEUTRAL_TEXT_RECORD_CONTRACT_REF,
        contract_version=NEUTRAL_TEXT_RECORD_CONTRACT_VERSION,
    )


def _refusal(service, diagnostic):
    with pytest.raises(ConsumerRefusal) as exc:
        service.read()
    assert exc.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    assert diagnostic in exc.value.diagnostic


def test_actual_record_snapshot_is_inert_and_does_not_close_or_mutate_owner():
    world = _selection(ef_py.RuntimeFacade(1))
    endpoint, owner = _source(world, "selected laboratory record Ω\n")
    first: SelectedReadService[NeutralTextRecordReading] = _service(world, endpoint)
    second = _service(world, endpoint)
    assert first.family is ConsumerCapabilityFamily.INFORMATION_VIEWS
    assert first.deployment_mode is ConsumerDeploymentMode.EMBEDDED
    assert first.contract_ref == "echelon_forge.neutral_text_record"
    assert first.contract_version == "1"
    assert NEUTRAL_TEXT_RECORD_ARTIFACT == b"echelon_forge.neutral_text_record.v1\n"
    assert not first.closed

    result = first.read()
    assert result == read_world_record(world, endpoint)
    assert result.text == endpoint.expected.value.text
    assert result.world_ref == world.world_ref
    assert result.copied_from is None
    assert result.descriptor_pin == endpoint.descriptor_pin
    assert result.artifact_pin == endpoint.artifact_pin
    assert not hasattr(result, "_world_expectation")
    assert not hasattr(result, "owner")
    assert not hasattr(result, "roster")
    with pytest.raises(FrozenInstanceError):
        result.text = "modified"
    with pytest.raises(AttributeError):
        result.world_ref.world_generation = 0

    assert world.owner.validate_native_snapshot_expectation(0, world.expectation).current()
    assert owner.is_current(endpoint.expected)
    first.close()
    first.close()
    assert first.closed and not second.closed
    assert owner.is_current(endpoint.expected)
    assert second.read() == result
    with pytest.raises(ConsumerRefusal) as exc:
        first.read()
    assert exc.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED


def test_actual_record_empty_text_is_a_value_but_missing_record_refuses():
    world = _selection(ef_py.RuntimeFacade(1))
    empty, owner = _endpoint()
    assert empty.expected.value is None
    _refusal(_service(world, empty), "source_empty")
    with pytest.raises(NeutralRecordTransferError, match="source_empty"):
        read_world_record(world, empty)
    text = replace(empty, expected=record_world_text(empty, world, ""))
    assert owner.is_current(text.expected)
    assert _service(world, text).read().text == ""
    _refusal(_service(world, empty), "record_stale")


def test_explicit_new_record_revision_required_without_silent_refresh():
    world = _selection(ef_py.RuntimeFacade(1))
    endpoint, owner = _source(world, "old")
    selected = _service(world, endpoint)
    historical = selected.read()
    fresh = replace(endpoint, expected=record_world_text(endpoint, world, "new"))
    assert owner.is_current(fresh.expected)
    assert not owner.is_current(endpoint.expected)
    _refusal(selected, "record_stale")
    assert historical.text == "old"
    assert _service(world, fresh).read().text == "new"


def test_record_in_existing_branch_preserves_provenance_and_refuses_stale_attachment():
    branch, endpoint, owner = _branch_record()
    world = _selection(branch)
    selected = _service(world, endpoint)
    result = selected.read()
    assert result.text == "record at capture Ω\n"
    assert result.world_ref == world.world_ref
    assert result.copied_from == endpoint.expected.value.copied_from
    assert result.copied_from != result.world_ref
    assert owner.is_current(endpoint.expected)
    assert branch.validate_snapshot_expectation(world.expectation).current()
    # Only trusted test assembly advances the actual empty native World.
    assert branch.step_pilot_actions([])
    assert owner.is_current(endpoint.expected)
    _refusal(selected, "world_state_not_current")
    # Re-selecting just the World state cannot refresh its record attachment.
    _refusal(_service(_selection(branch), endpoint), "world_attachment_stale")
    assert result.text == "record at capture Ω\n"


@pytest.mark.parametrize(
    "invalid,diagnostic",
    [
        ("descriptor", "member_resource_descriptor_pin_mismatch"),
        ("artifact", "endpoint_unsupported"),
        ("foreign_member", "member_owner_mismatch"),
        ("foreign_revision", "record_stale"),
        ("world_scope", "world_attachment_mismatch"),
        ("reset", "member_rejected"),
        ("retire", "member_rejected"),
    ],
)
def test_record_reads_refuse_wrong_actual_scope_or_retired_selection(invalid, diagnostic):
    world = _selection(ef_py.RuntimeFacade(1))
    endpoint, owner = _source(world)
    selected_world = world
    selected_endpoint = endpoint
    if invalid == "descriptor":
        selected_endpoint = replace(endpoint, descriptor_pin=_pin(b"wrong descriptor"))
    elif invalid == "artifact":
        selected_endpoint = replace(endpoint, artifact_pin=_pin(b"wrong artifact"))
    elif invalid == "foreign_member":
        foreign, _ = _endpoint()
        selected_endpoint = replace(endpoint, member=foreign.member)
    elif invalid == "foreign_revision":
        foreign, _ = _endpoint()
        selected_endpoint = replace(endpoint, expected=foreign.expected)
    elif invalid == "world_scope":
        selected_world = _selection(ef_py.RuntimeFacade(1))
    elif invalid == "reset":
        endpoint.roster.reset(episode_seed=4)
    else:
        endpoint.roster.retire_member(endpoint.member)
    _refusal(_service(selected_world, selected_endpoint), diagnostic)
    assert world.owner.validate_native_snapshot_expectation(0, world.expectation).current()
    if invalid not in {"reset", "retire"}:
        assert owner.is_current(endpoint.expected)


@pytest.mark.parametrize("ref,version", [
    ("unrelated", "1"),
    (NEUTRAL_TEXT_RECORD_CONTRACT_REF, "2"),
    (NEUTRAL_TEXT_RECORD_CONTRACT_REF, 1),
])
def test_selected_record_read_requires_exact_contract(ref, version):
    world = _selection(ef_py.RuntimeFacade(1))
    endpoint, owner = _source(world)
    with pytest.raises(ConsumerRefusal) as exc:
        NeutralTextRecordConsumerService(world, endpoint, contract_ref=ref, contract_version=version)
    assert exc.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT
    assert owner.is_current(endpoint.expected)
