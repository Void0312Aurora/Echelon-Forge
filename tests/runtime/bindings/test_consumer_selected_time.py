"""Actual neutral Native configured cadence, publication facts and selected control."""

from __future__ import annotations

from dataclasses import replace

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode  # noqa: E402
from echelon_forge_sdk.contracts.consumer_completion import RoomStepRecordState  # noqa: E402
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason  # noqa: E402
from echelon_forge_sdk.contracts.consumer_time import (  # noqa: E402
    ROOM_STEP_CONTROL_SERVICE,
    ROOM_TIME_FACTS_SERVICE,
    ROOM_TIME_FACTS_V2_SERVICE,
    SelectedFixedStepControlAccess,
    SelectedTimeFactsAccess,
    TimeControlRefusal,
    TimeControlRefusalCode,
)
from python.simulation.consumer_completion import RoomStepStatusService  # noqa: E402
from python.simulation.consumer_time import (  # noqa: E402
    RoomTimeFactsService,
    acquire_room_fixed_step_control,
    create_room_time_facts_host,
)
from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner  # noqa: E402
from tests.runtime.bindings.consumer_neutral_owner_fixtures import _worlds  # noqa: E402
from tests.runtime.bindings.test_reference_physics_facade_bindings import (  # noqa: E402
    PLAN_PATH, _ordinary_room_descriptor, _ordinary_room_setup, _request,
)


def _selected(runtime=None, ref=None):
    if runtime is None:
        runtime, _, (ref,) = _worlds()
    readout = runtime.read_room_temperature(ref)
    source = runtime.runtime_entity_ref(readout)
    episode = runtime.runtime_episode_ref(readout)
    owner = RoomTemperatureObservationOwner(runtime, source)
    return runtime, ref, owner, episode


def _reader(owner):
    route = ROOM_TIME_FACTS_SERVICE
    return RoomTimeFactsService(owner, contract_ref=route.contract_ref, contract_version=route.contract_version)


def _acquire(owner, episode, expected):
    route = ROOM_STEP_CONTROL_SERVICE
    return acquire_room_fixed_step_control(
        owner, episode, expected=expected, contract_ref=route.contract_ref, contract_version=route.contract_version,
    )


def _native_index(runtime, ref):
    return runtime.read_room_temperature(ref).publication_index


def _owner_refusal(call, diagnostic):
    with pytest.raises(ConsumerRefusal) as exc:
        call()
    assert exc.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    assert diagnostic in exc.value.diagnostic


def test_v2_selected_time_facts_negotiates_actual_count_without_changing_v1_control():
    runtime, ref, owner, episode = _selected()
    route = ROOM_TIME_FACTS_V2_SERVICE
    host = create_room_time_facts_host(owner, contract_version=route.contract_version)
    new = host.attach(route).service(route.family, contract_ref=route.contract_ref,
                                     contract_version=route.contract_version)
    old = _reader(owner)
    v1, v2 = old.read(), new.read()
    assert v1.world_step_index is None
    assert v2.world_step_index == 0
    assert v2 == replace(v1, selection=route, world_step_index=0)
    with pytest.raises(ConsumerRefusal):
        host.attach(ROOM_TIME_FACTS_SERVICE)
    with pytest.raises(ConsumerRefusal) as failure:
        create_room_time_facts_host(owner, contract_version="3")
    assert failure.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT
    # Existing v1 control cannot acquire authority from v2 detached evidence.
    with pytest.raises(TimeControlRefusal) as failure:
        _acquire(owner, episode, v2)
    assert failure.value.code is TimeControlRefusalCode.WRONG_TIME_SCOPE
    control = _acquire(owner, episode, v1)
    assert new.read() == v2
    assert control.execute().state is RoomStepRecordState.PUBLISHED
    assert new.read().world_step_index == 1
    assert new.read().publication_cursor.publication_index == _native_index(runtime, ref) == 1
    assert old.read().world_step_index is None
    control.release()
    new.close()
    with pytest.raises(ConsumerRefusal) as failure:
        new.read()
    assert failure.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    old.close()
    host.close()


def test_v2_reads_independent_actual_world_positions_and_unqualified_lineage_stays_unknown():
    runtime, setup, refs = _worlds(2)
    route = ROOM_TIME_FACTS_V2_SERVICE

    def service(ref):
        selected = runtime.runtime_entity_ref(runtime.read_room_temperature(ref))
        return RoomTimeFactsService(
            RoomTemperatureObservationOwner(runtime, selected),
            contract_ref=route.contract_ref, contract_version=route.contract_version,
        )

    first, second = (service(ref) for ref in refs)
    assert first.read().world_step_index == 0 == second.read().world_step_index
    runtime.step_batch()
    assert first.read().world_step_index == 1 == second.read().world_step_index
    # The maintained compatibility query uses a raw Flecs const-world lease,
    # which cannot certify read-only effects. Only this actual World lineage
    # is retired; an independent selected sibling is unaffected.
    runtime.get_instrument_states_batch([refs[0]])
    retired = first.read()
    assert retired.world_step_index is None
    assert retired.simulation_time_seconds == 0.25
    assert retired.publication_cursor.publication_index == 1
    assert second.read().world_step_index == 1
    runtime.step_batch()
    assert first.read().world_step_index is None
    assert first.read().simulation_time_seconds == 0.5
    assert second.read().world_step_index == 2
    results = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert all(result.materialized for result in results)
    _owner_refusal(first.read, "selected_room_not_current")
    _owner_refusal(second.read, "selected_room_not_current")
    ref = ef_py.WorldEntityRef()
    ref.world_index = results[0].world_index
    ref.entity_id = results[0].entity_id
    fresh = service(ref)
    assert fresh.read().world_step_index == 0
    first.close()
    second.close()
    fresh.close()


def test_actual_time_facts_and_single_exact_control_readers_coexist():
    runtime, ref, owner, episode = _selected()
    route = ROOM_TIME_FACTS_SERVICE
    host = create_room_time_facts_host(owner)
    first = host.attach(route).service(route.family, contract_ref=route.contract_ref,
                                       contract_version=route.contract_version)
    other = _reader(owner)
    assert isinstance(other, SelectedTimeFactsAccess)
    assert other.family is ConsumerCapabilityFamily.DYNAMICS_TIME
    assert other.deployment_mode is ConsumerDeploymentMode.EMBEDDED
    zero = first.read()
    assert zero == other.read()
    assert zero.configured_step_seconds == runtime.world_time_step(0) == 0.25
    assert zero.publication_cursor.publication_index == _native_index(runtime, ref) == 0
    assert zero.last_publication_interval_seconds is None
    assert zero.simulation_time_seconds == runtime.selected_room_elapsed_simulation_time_seconds(owner.expected_room, 0) == 0.0
    assert zero.world_step_index is None
    actual_step = runtime.selected_room_committed_world_step_index
    assert actual_step(owner.expected_room, 0) == 0

    controller = _acquire(owner, episode, zero)
    assert isinstance(controller, SelectedFixedStepControlAccess)
    assert controller.family is ConsumerCapabilityFamily.DYNAMICS_TIME
    assert controller.grant.before == zero
    assert controller.read_status().selected == controller.grant.admitted_step
    assert controller.read_status().state is RoomStepRecordState.ADMITTED
    assert _native_index(runtime, ref) == 0 and other.read() == zero
    assert actual_step(owner.expected_room, 0) == 0
    # A separate trusted acquisition path competes for the actual Native slot,
    # not a Python-local broker. Ordinary read-only consumers still coexist.
    independent_owner = RoomTemperatureObservationOwner(runtime, owner.expected_room)
    _owner_refusal(lambda: _acquire(independent_owner, episode, zero), "occupied")
    assert first.read() == zero
    first.close()
    assert first.closed and not other.closed and not controller.closed

    published = controller.execute()
    assert published.state is RoomStepRecordState.PUBLISHED
    assert published.terminal_outcome.publication_index == _native_index(runtime, ref) == 1
    after = other.read()
    assert after.publication_cursor.publication_index == 1
    assert after.last_publication_interval_seconds == runtime.read_room_temperature(ref).source_publication_interval_seconds
    assert after.configured_step_seconds == runtime.world_time_step(0)
    assert after.simulation_time_seconds == runtime.selected_room_elapsed_simulation_time_seconds(owner.expected_room, 1) == 0.25
    assert after.world_step_index is None
    assert actual_step(owner.expected_room, 1) == 1
    # Duplicates cannot execute another step or turn a publication into cancellation.
    assert controller.execute() == published == controller.cancel_before_execution()
    assert _native_index(runtime, ref) == 1
    _owner_refusal(lambda: _acquire(independent_owner, episode, after), "occupied")
    assert controller.release() == published
    assert controller.closed
    controller.close()
    with pytest.raises(ConsumerRefusal) as exc:
        controller.execute()
    assert exc.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    # The exact owner slot is now empty. Trusted next acquisition creates a
    # distinct actual admitted request, not reuse of the previous detached grant.
    next_controller = _acquire(independent_owner, episode, after)
    assert next_controller.grant.admitted_step.request_ref != controller.grant.admitted_step.request_ref
    retired = next_controller.release()  # pending release explicitly cancels
    assert retired.state is RoomStepRecordState.NOT_EXECUTED
    assert retired.terminal_result_ref is not None
    assert _native_index(runtime, ref) == 1
    assert other.read() == after
    host.close()
    other.close()


def test_selected_native_elapsed_clock_requires_current_room_publication_and_resets():
    runtime, setup, (ref,) = _worlds()
    _, _, owner, _ = _selected(runtime, ref)
    selected = owner.expected_room
    foreign, _, foreign_owner, _ = _selected()
    elapsed = runtime.selected_room_elapsed_simulation_time_seconds
    step = runtime.selected_room_committed_world_step_index
    assert elapsed(selected, 0) == 0.0
    assert step(selected, 0) == 0
    with pytest.raises(ValueError, match="World"):
        step(foreign_owner.expected_room, 0)
    with pytest.raises(ValueError, match="publication"):
        elapsed(selected, 1)
    with pytest.raises(ValueError, match="World"):
        elapsed(foreign_owner.expected_room, 0)
    with pytest.raises(ValueError, match="World"):
        foreign.selected_room_elapsed_simulation_time_seconds(selected, 0)

    runtime.step_batch()
    assert elapsed(selected, 1) == 0.25
    assert step(selected, 1) == 1
    with pytest.raises(ValueError, match="publication"):
        step(selected, 0)
    assert _reader(owner).read().simulation_time_seconds == elapsed(selected, 1)
    with pytest.raises(ValueError, match="publication"):
        elapsed(selected, 0)

    # Actual owner setup retires the room reference and resets the World's
    # clock, even if raw local IDs can be reused. A new configured cadence is
    # not used to synthesize elapsed time or an authoritative World step.
    setup.time_steps = [0.1]
    room, = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert room.materialized
    with pytest.raises(ValueError, match="World"):
        elapsed(selected, 0)
    ref = ef_py.WorldEntityRef()
    ref.world_index = room.world_index
    ref.entity_id = room.entity_id
    _, _, new_owner, _ = _selected(runtime, ref)
    reader = _reader(new_owner)
    zero = reader.read()
    assert zero.simulation_time_seconds == elapsed(new_owner.expected_room, 0) == 0.0
    assert step(new_owner.expected_room, 0) == 0
    with pytest.raises(ValueError, match="World"):
        step(selected, 0)
    assert zero.configured_step_seconds == pytest.approx(0.1)
    assert zero.world_step_index is None
    runtime.step_batch()
    runtime.step_batch()
    current = reader.read()
    assert current.publication_cursor.publication_index == 2
    assert current.simulation_time_seconds == elapsed(new_owner.expected_room, 2)
    assert current.simulation_time_seconds == pytest.approx(0.2)
    assert current.world_step_index is None
    assert step(new_owner.expected_room, 2) == 2


def test_scope_refusals_precede_actual_admission_and_independent_worlds_can_control():
    runtime, ref, owner, episode = _selected()
    foreign, foreign_ref, foreign_owner, foreign_episode = _selected()
    first, other = _reader(owner), _reader(foreign_owner)
    zero, foreign_zero = first.read(), other.read()
    with pytest.raises(TimeControlRefusal) as exc:
        _acquire(owner, episode, foreign_zero)
    assert exc.value.code is TimeControlRefusalCode.WRONG_TIME_SCOPE
    with pytest.raises(TimeControlRefusal) as exc:
        _acquire(owner, episode, None)
    assert exc.value.code is TimeControlRefusalCode.INVALID_EXPECTATION
    with pytest.raises(TimeControlRefusal) as exc:
        _acquire(owner, episode, replace(zero, configured_step_seconds=0.5))
    assert exc.value.code is TimeControlRefusalCode.TIME_EXPECTATION_CHANGED
    _owner_refusal(lambda: _acquire(owner, foreign_episode, zero), "exact current")
    route = ROOM_STEP_CONTROL_SERVICE
    with pytest.raises(ConsumerRefusal) as exc:
        acquire_room_fixed_step_control(owner, episode, expected=zero,
                                        contract_ref=route.contract_ref, contract_version="2")
    assert exc.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT
    assert _native_index(runtime, ref) == _native_index(foreign, foreign_ref) == 0

    runtime.step_batch()
    with pytest.raises(TimeControlRefusal) as exc:
        _acquire(owner, episode, zero)
    assert exc.value.code is TimeControlRefusalCode.TIME_EXPECTATION_CHANGED
    current = first.read()
    # Rejected expectations did not occupy any actual Native reservation.
    one = _acquire(owner, episode, current)
    independent = _acquire(foreign_owner, foreign_episode, foreign_zero)
    assert one.execute().state is RoomStepRecordState.PUBLISHED
    assert _native_index(runtime, ref) == 2 and _native_index(foreign, foreign_ref) == 0
    assert independent.execute().state is RoomStepRecordState.PUBLISHED
    assert _native_index(foreign, foreign_ref) == 1
    one.close()
    independent.close()


def test_legacy_step_reset_and_external_release_never_adopt_old_grant():
    runtime, ref, owner, episode = _selected()
    reader = _reader(owner)
    grant = _acquire(owner, episode, reader.read())
    runtime.step_batch()  # trusted legacy path still exists; not this request
    legacy = runtime.runtime_result_ref(runtime.read_room_temperature(ref))
    ended = grant.execute()
    assert ended.state is RoomStepRecordState.NOT_EXECUTED
    assert ended.terminal_result_ref.value["request"] == grant.grant.admitted_step.request_ref.value
    # Explicitly compare actual owner result identity and exact selected request.
    from python.simulation.native_identity_projection import project_native_request_ref
    assert project_native_request_ref(legacy.request)[0] != grant.grant.admitted_step.request_ref.data
    grant.close()
    pending = _acquire(owner, episode, reader.read())
    runtime.reset_batch()
    assert pending.execute().state is RoomStepRecordState.NOT_EXECUTED
    assert pending.release().state is RoomStepRecordState.NOT_EXECUTED
    _owner_refusal(reader.read, "selected_room_not_current")

    # External release while a local controller still exists cannot rebind it
    # to any later actual admission. Controller has no raw Native handle API.
    runtime, ref, owner, episode = _selected()
    zero = _reader(owner).read()
    old = _acquire(owner, episode, zero)
    # Test-only trusted assembler uses the private actual issued request,
    # not an identity reconstructed from the detached grant.
    request = old._request
    runtime.cancel_admitted_room_step_before_execution(request)
    runtime.release_selected_room_step_status(request)
    new = _acquire(owner, episode, zero)
    assert old.execute().state is RoomStepRecordState.NOT_RETAINED
    assert old.release().state is RoomStepRecordState.NOT_RETAINED
    assert new.read_status().state is RoomStepRecordState.ADMITTED
    assert new.execute().state is RoomStepRecordState.PUBLISHED
    new.close()


def test_native_failure_propagates_and_no_reexecution_after_unknown_effect():
    _, descriptor = _ordinary_room_descriptor()
    setup = _ordinary_room_setup(descriptor)
    # Actual neutral reference physics stability refusal, not a mock backend.
    bad = _request(0, 100.0)
    bad.side = ef_py.Side.Neutral
    setup.typed_platform_spawn_requests = [*setup.typed_platform_spawn_requests, bad]
    runtime = ef_py.RuntimeFacade(1, PLAN_PATH.read_text(encoding="utf-8"))
    room, failed_model = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert room.materialized and failed_model.materialized
    ref = ef_py.WorldEntityRef()
    ref.entity_id = room.entity_id
    runtime, _, owner, episode = _selected(runtime, ref)
    reader = _reader(owner)
    route = ROOM_TIME_FACTS_V2_SERVICE
    versioned = RoomTimeFactsService(owner, contract_ref=route.contract_ref,
                                     contract_version=route.contract_version)
    assert versioned.read().world_step_index == 0
    controller = _acquire(owner, episode, reader.read())
    with pytest.raises(RuntimeError, match="stability contract"):
        controller.execute()
    assert not runtime.batch_failure_status().healthy
    with pytest.raises(ValueError, match="World"):
        runtime.selected_room_elapsed_simulation_time_seconds(owner.expected_room, 0)
    with pytest.raises(ValueError, match="World"):
        runtime.selected_room_committed_world_step_index(owner.expected_room, 0)
    _owner_refusal(reader.read, "selected_room_not_current")
    _owner_refusal(versioned.read, "selected_room_not_current")
    versioned.close()
    unknown = controller.read_status()
    assert unknown.state is RoomStepRecordState.OUTCOME_UNAVAILABLE
    assert unknown.terminal_outcome is None and unknown.terminal_result_ref is not None
    assert controller.execute() == unknown
    assert controller.release() == unknown


def test_pre_effect_cadence_mismatch_cancels_actual_request_and_acquire_cleanup(monkeypatch):
    runtime, ref, owner, episode = _selected()
    zero = _reader(owner).read()
    controller = _acquire(owner, episode, zero)
    original_read = RoomTimeFactsService.read

    def changed(reader):
        # Test-only injected inconsistent cadence at the control boundary.
        # Do not assert Native permits changing cadence in the same epoch.
        return replace(original_read(reader), configured_step_seconds=0.5)

    with monkeypatch.context() as patch:
        patch.setattr(RoomTimeFactsService, "read", changed)
        with pytest.raises(TimeControlRefusal) as exc:
            controller.execute()
        assert exc.value.code is TimeControlRefusalCode.TIME_EXPECTATION_CHANGED
    assert controller.read_status().state is RoomStepRecordState.NOT_EXECUTED
    assert _native_index(runtime, ref) == 0
    controller.close()

    def fault(_):
        raise RuntimeError("test status projection failure after admission")

    # Failed holder assembly after actual Native admission retires that exact
    # slot before re-raising. No effect or hidden owner reservation remains.
    with monkeypatch.context() as patch:
        patch.setattr(RoomStepStatusService, "read", fault)
        with pytest.raises(RuntimeError, match="test status projection failure"):
            _acquire(owner, episode, zero)
    assert _native_index(runtime, ref) == 0
    fresh = _acquire(owner, episode, zero)
    assert fresh.read_status().state is RoomStepRecordState.ADMITTED
    assert fresh.grant.admitted_step.request_ref != controller.grant.admitted_step.request_ref
    fresh.close()


def test_release_projection_fault_retires_actual_slot_and_closes_access(monkeypatch):
    runtime, ref, owner, episode = _selected()
    zero = _reader(owner).read()
    holder = _acquire(owner, episode, zero)

    def fault(_):
        raise RuntimeError("test status projection failure on release")

    with monkeypatch.context() as patch:
        patch.setattr(RoomStepStatusService, "read", fault)
        with pytest.raises(RuntimeError, match="test status projection failure"):
            holder.release()
    assert holder.closed
    assert _native_index(runtime, ref) == 0
    # Owner cleanup uses exact Native status even if its passive projection
    # failed. No fabricated status or leftover block of the next admission.
    new = _acquire(owner, episode, zero)
    assert new.grant.admitted_step.request_ref != holder.grant.admitted_step.request_ref
    assert new.read_status().state is RoomStepRecordState.ADMITTED
    new.close()


def test_selected_clock_and_batch_members_keep_independent_actual_world_cadences():
    """Distinct real World clocks, no common elapsed inferred from batch index."""
    from echelon_forge_sdk.contracts.consumer_batch import ROOM_TEMPERATURE_BATCH_SERVICE
    from python.simulation.consumer_batch import RoomTemperatureBatchReadService

    runtime, setup, _ = _worlds(2)
    setup.time_steps = [0.125, 0.375]
    results = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert len(results) == 2 and all(result.materialized for result in results)
    owners = []
    refs = []
    for result in results:
        local = ef_py.WorldEntityRef()
        local.world_index = result.world_index
        local.entity_id = result.entity_id
        refs.append(local)
        owners.append(RoomTemperatureObservationOwner(runtime, runtime.runtime_entity_ref(runtime.read_room_temperature(local))))
    first, second = tuple(_reader(owner) for owner in owners)
    route = ROOM_TEMPERATURE_BATCH_SERVICE
    batch = RoomTemperatureBatchReadService(
        tuple(reversed(owners)), contract_ref=route.contract_ref, contract_version=route.contract_version,
    )
    try:
        assert first.read().simulation_time_seconds == second.read().simulation_time_seconds == 0.0
        runtime.step_batch()
        facts = (first.read(), second.read())
        reading = batch.read()
        assert tuple(fact.simulation_time_seconds for fact in facts) == (0.125, 0.375)
        assert tuple(fact.configured_step_seconds for fact in facts) == (0.125, 0.375)
        assert all(fact.publication_cursor.publication_index == 1 for fact in facts)
        assert tuple(reading.values.row_values(i)[1] for i in range(2)) == (0.375, 0.125)
        assert tuple(member.publication.position.cursor for member in reading.members) == tuple(
            fact.publication_cursor for fact in reversed(facts)
        )
        runtime.resize(1)
        assert first.read().simulation_time_seconds == 0.125
        _owner_refusal(second.read, "selected_room_not_current")
        retired = batch.read()
        assert retired.values.row_values(0) == (None, None)
        assert retired.values.row_values(1)[1] == 0.125
        assert reading.values.row_values(0)[1] == 0.375
    finally:
        first.close()
        second.close()
        batch.close()
