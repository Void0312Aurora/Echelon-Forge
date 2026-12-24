"""Latest selected publication evidence from the actual ordinary-room owner."""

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
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason  # noqa: E402
from echelon_forge_sdk.contracts.consumer_publication import (  # noqa: E402
    ROOM_TEMPERATURE_PUBLICATION_SERVICE,
    LatestPublicationAccess,
    PublicationProgress,
    PublicationRefusal,
    PublicationRefusalCode,
)
from echelon_forge_sdk.contracts.runtime_identity_projection import read_verified_runtime_identity  # noqa: E402
from python.simulation.consumer_publication import RoomTemperatureLatestPublicationAccess  # noqa: E402
from python.simulation.consumer_room import RoomTemperatureConsumerService  # noqa: E402
from python.simulation.native_identity_projection import project_native_world_ref  # noqa: E402
from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner  # noqa: E402
from tests.runtime.bindings.consumer_neutral_owner_fixtures import _worlds  # noqa: E402


def _owner(runtime, ref):
    return RoomTemperatureObservationOwner(runtime, runtime.runtime_entity_ref(runtime.read_room_temperature(ref)))


def _access(owner, *, contract_ref="ef.runtime.ordinary_room_temperature.latest_publication", version="1"):
    # Exact selection independent of a cursor or an owner-produced result.
    return RoomTemperatureLatestPublicationAccess(
        owner, contract_ref=contract_ref, contract_version=version,
    )


def _verify_source(publication, owner):
    source = publication.position.cursor.source
    projected = read_verified_runtime_identity(source.identity_bytes, selection=source.identity).value
    assert source.selection == ROOM_TEMPERATURE_PUBLICATION_SERVICE
    entity = owner.expected_room
    assert projected["entity_id"] == entity.entity_id
    assert projected["entity_generation"] == entity.entity_generation
    world = projected["world"]
    assert world["world_slot"] == entity.world.world_slot
    assert world["world_generation"] == entity.world.world_generation
    assert world["incarnation"]["incarnation_epoch"] == entity.world.incarnation.incarnation_epoch
    for field in ("host_id", "boot_id"):
        identity = getattr(entity.world.incarnation.host, field)
        assert world["incarnation"]["host"][field] == {"high": identity.high, "low": identity.low}


def test_actual_latest_pull_baseline_same_next_gap_and_independent_close():
    runtime, _, (ref,) = _worlds()
    owner = _owner(runtime, ref)
    with pytest.raises(TypeError):
        project_native_world_ref(owner.expected_room)
    first = _access(owner)
    another = _access(owner)
    assert isinstance(first, LatestPublicationAccess)
    assert first.family is ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING
    assert first.deployment_mode is ConsumerDeploymentMode.EMBEDDED

    initial = first.read_latest()
    assert initial.position.progress is PublicationProgress.BASELINE
    assert initial.position.cursor.publication_index == 0
    assert initial.position.skipped_publication_count is None
    assert initial.source_publication_interval_seconds is None
    assert initial.temperature_kelvin == runtime.read_room_temperature(ref).source_temperature_kelvin
    _verify_source(initial, owner)
    with pytest.raises(FrozenInstanceError):
        initial.position.cursor.publication_index = 2

    position = initial.position.cursor
    repeated = first.read_latest(cursor=position)
    assert repeated.position.progress is PublicationProgress.SAME_INDEX
    assert repeated.position.skipped_publication_count == 0
    assert repeated.position.cursor == position
    runtime.step_batch()
    one = first.read_latest(cursor=position)
    assert one.position.progress is PublicationProgress.NEXT
    assert one.position.skipped_publication_count == 0
    assert one.position.cursor.publication_index == 1

    runtime.step_batch()
    runtime.step_batch()
    after = first.read_latest(cursor=one.position.cursor)
    assert after.position.progress is PublicationProgress.GAP
    assert after.position.skipped_publication_count == 1
    assert after.position.cursor.publication_index == 3
    actual = runtime.read_room_temperature(ref)
    assert (
        after.temperature_kelvin,
        after.source_publication_interval_seconds,
        after.binding_id,
        after.graph_identity_digest,
        after.parameter_overrides_sha256,
        after.identity_digest,
    ) == (
        actual.source_temperature_kelvin,
        actual.source_publication_interval_seconds,
        actual.binding_id,
        actual.graph_identity_digest,
        actual.parameter_overrides_sha256,
        actual.identity_digest,
    )
    assert initial.position.cursor.publication_index == 0
    assert initial.position.cursor.source == after.position.cursor.source

    # Baseline at nonzero index does not claim coverage before that read.
    baseline = another.read_latest()
    assert baseline.position.cursor == after.position.cursor
    assert baseline.position.progress is PublicationProgress.BASELINE
    assert baseline.position.skipped_publication_count is None
    # This is a comparison cursor, not stateful delivery or an ack token.
    # Repeated/old cursors make repeatable comparisons to actual latest.
    also_after = another.read_latest(cursor=position)
    assert also_after.position.progress is PublicationProgress.GAP
    assert also_after.position.skipped_publication_count == 2

    first.close()
    first.close()
    assert first.closed and not another.closed
    with pytest.raises(ConsumerRefusal) as exc:
        first.read_latest(cursor=position)
    assert exc.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    assert another.read_latest(cursor=after.position.cursor).position.progress is PublicationProgress.SAME_INDEX
    assert runtime.runtime_entity_ref_is_current(owner.expected_room)
    another.close()


def test_wrong_source_view_future_cursor_and_non_cursor_refusal():
    runtime, _, (first_ref, second_ref) = _worlds(2)
    foreign, _, (foreign_ref,) = _worlds()
    first, second, other = (
        _access(_owner(runtime, first_ref)), _access(_owner(runtime, second_ref)),
        _access(_owner(foreign, foreign_ref)),
    )
    position = first.read_latest().position.cursor
    other_view = replace(
        position,
        source=replace(position.source, selection=replace(position.source.selection, contract_version="2")),
    )
    for wrong in (second.read_latest().position.cursor, other.read_latest().position.cursor, other_view):
        with pytest.raises(PublicationRefusal) as exc:
            first.read_latest(cursor=wrong)
        assert exc.value.code is PublicationRefusalCode.WRONG_CURSOR_SOURCE
    with pytest.raises(PublicationRefusal) as exc:
        first.read_latest(cursor={"publication_index": 0})
    assert exc.value.code is PublicationRefusalCode.INVALID_CURSOR
    with pytest.raises(PublicationRefusal) as exc:
        first.read_latest(cursor=replace(position, publication_index=1))
    assert exc.value.code is PublicationRefusalCode.CURSOR_AHEAD_OF_PUBLICATION
    assert first.read_latest(cursor=position).position.progress is PublicationProgress.SAME_INDEX
    assert runtime.read_room_temperature(first_ref).publication_index == 0
    assert runtime.read_room_temperature(second_ref).publication_index == 0
    for access in (first, second, other):
        access.close()


def test_owner_lifetime_not_replaced_by_retained_or_detached_cursor():
    runtime, setup, (ref,) = _worlds()
    owner = _owner(runtime, ref)
    old = _access(owner)
    initial = old.read_latest()
    runtime.step_batch()
    last = old.read_latest(cursor=initial.position.cursor)
    replacement, = runtime.apply_world_setup(setup).typed_platform_spawn_results
    local = ef_py.WorldEntityRef()
    local.world_index = replacement.world_index
    local.entity_id = replacement.entity_id
    new_owner = _owner(runtime, local)
    assert new_owner.expected_room != owner.expected_room
    for cursor in (None, initial.position.cursor, last.position.cursor):
        with pytest.raises(ConsumerRefusal) as exc:
            old.read_latest(cursor=cursor)
        assert exc.value.reason is ConsumerRefusalReason.OWNER_REFUSED
        assert exc.value.diagnostic == "room_observation.selected_room_not_current"
    fresh = _access(new_owner)
    assert fresh.read_latest().position.cursor.publication_index == 0
    with pytest.raises(PublicationRefusal) as exc:
        fresh.read_latest(cursor=initial.position.cursor)
    assert exc.value.code is PublicationRefusalCode.WRONG_CURSOR_SOURCE
    runtime.resize(0)
    with pytest.raises(ConsumerRefusal) as exc:
        fresh.read_latest()
    assert exc.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    old.close()
    fresh.close()


def test_result_bound_source_and_unsupported_contract_are_not_latest_access():
    runtime, _, (ref,) = _worlds()
    initial = runtime.read_room_temperature(ref)
    runtime.runtime_episode_ref(initial)
    runtime.step_batch()
    result = runtime.runtime_result_ref(runtime.read_room_temperature(ref))
    pinned = RoomTemperatureObservationOwner(runtime, runtime.runtime_entity_ref(runtime.read_room_temperature(ref)),
                                             expected_result=result)
    with pytest.raises(ConsumerRefusal) as exc:
        _access(pinned)
    assert exc.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT
    for name, version in (("other", "1"), ("ef.runtime.ordinary_room_temperature.latest_publication", "2")):
        with pytest.raises(ConsumerRefusal) as exc:
            _access(_owner(runtime, ref), contract_ref=name, version=version)
        assert exc.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT


def test_index_regression_is_not_a_new_baseline_or_gap(monkeypatch):
    runtime, _, (ref,) = _worlds()
    owner = _owner(runtime, ref)
    old_reader = RoomTemperatureConsumerService(
        owner, contract_ref="runtime.ordinary_room_temperature", contract_version="1.0",
    )
    older = old_reader.read()
    access = _access(owner)
    access.read_latest()
    runtime.step_batch()
    latest = access.read_latest()
    assert latest.position.cursor.publication_index == 1
    # Fault injection at the old reader's return boundary, *not* a claim
    # that actual Native publications can regress within the same lifetime.
    monkeypatch.setattr(RoomTemperatureConsumerService, "read", lambda _: older)
    for cursor in (None, latest.position.cursor):
        with pytest.raises(PublicationRefusal) as exc:
            access.read_latest(cursor=cursor)
        assert exc.value.code is PublicationRefusalCode.OWNER_INDEX_REGRESSION
    access.close()
    old_reader.close()


def test_unexpected_owner_error_stays_observable(monkeypatch):
    runtime, _, (ref,) = _worlds()
    access = _access(_owner(runtime, ref))

    def unexpected(_):
        raise RuntimeError("owner implementation failure")

    monkeypatch.setattr(RoomTemperatureObservationOwner, "read_selected", unexpected)
    with pytest.raises(RuntimeError, match="owner implementation failure") as exc:
        access.read_latest()
    assert not isinstance(exc.value, ConsumerRefusal)
    access.close()
