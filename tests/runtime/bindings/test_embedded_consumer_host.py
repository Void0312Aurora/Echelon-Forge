"""Actual neutral selected owner through a trusted embedded Host/session route."""
from __future__ import annotations

from copy import copy, deepcopy
from dataclasses import replace
import gc
from threading import Thread, get_ident
import weakref
from uuid import uuid4

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

from echelon_forge_sdk.contracts.consumer_capabilities import (  # noqa: E402
    ConsumerCapabilityFamily,
    ConsumerDeploymentMode,
)
from echelon_forge_sdk.contracts.consumer_host import (  # noqa: E402
    ConsumerRefusal,
    ConsumerRefusalReason,
    ConsumerServiceSelection,
    SelectedReadService,
)
from echelon_forge_sdk.contracts.consumer_operations import LocalReadAttemptState  # noqa: E402
from echelon_forge_sdk.contracts.consumer_time import ROOM_TIME_FACTS_SERVICE  # noqa: E402
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost  # noqa: E402
from python.simulation.consumer_room import (  # noqa: E402
    RoomTemperatureConsumerService,
    create_room_temperature_read_host,
)
from python.simulation.consumer_time import RoomTimeFactsService, create_room_time_facts_host  # noqa: E402
from python.simulation.room_temperature_observation import (  # noqa: E402
    RoomObservationRefusal,
    RoomTemperatureObservationOwner,
)
from tests.runtime.bindings.test_room_temperature_policy_observation import _worlds  # noqa: E402


_SELECTION = ConsumerServiceSelection(
    ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS, "runtime.ordinary_room_temperature", "1.0",
)


def _route(session, selection=_SELECTION):
    return session.service(
        selection.family, contract_ref=selection.contract_ref,
        contract_version=selection.contract_version,
    )


def _owner(runtime, ref, **kwargs):
    return RoomTemperatureObservationOwner(
        runtime, runtime.runtime_entity_ref(runtime.read_room_temperature(ref)), **kwargs,
    )


def _reader(owner):
    return RoomTemperatureConsumerService(
        owner, contract_ref=_SELECTION.contract_ref, contract_version=_SELECTION.contract_version,
    )


def _assert_refuses(reason, call):
    with pytest.raises(ConsumerRefusal) as exc:
        call()
    assert exc.value.reason is reason


def test_prebound_native_host_routes_exact_selection_and_releases_only_local_readers():
    runtime, _, (ref,) = _worlds()
    owner = _owner(runtime, ref)
    host = create_room_temperature_read_host(owner)
    assert host.deployment_mode is ConsumerDeploymentMode.EMBEDDED
    assert not host.closed
    for wrong in (
        replace(_SELECTION, family=ConsumerCapabilityFamily.INFORMATION_VIEWS),
        replace(_SELECTION, contract_ref="other"),
        replace(_SELECTION, contract_version="1.1"), owner.expected_room,
    ):
        _assert_refuses(ConsumerRefusalReason.UNSUPPORTED_CONTRACT, lambda: host.attach(wrong))

    first = host.attach(_SELECTION)
    second = host.attach(_SELECTION)
    assert first is not second and not first.closed and not second.closed
    for wrong in (
        replace(_SELECTION, family=ConsumerCapabilityFamily.INFORMATION_VIEWS),
        replace(_SELECTION, contract_version="1.1"),
    ):
        _assert_refuses(ConsumerRefusalReason.UNSUPPORTED_CONTRACT, lambda: _route(first, wrong))
    first_reader, second_reader = _route(first), _route(second)
    assert isinstance(first_reader, SelectedReadService)
    assert first_reader is _route(first) and second_reader is _route(second)
    assert first_reader is not second_reader
    assert first_reader.read().source_facts["entity"] == owner.expected_room
    assert first_reader.read().source_facts["publication_index"] == 0
    assert second_reader.read().values == first_reader.read().values
    runtime.step_batch()
    assert second_reader.read().source_facts["publication_index"] == 1

    first.close()
    first.close()
    assert first.closed and first_reader.closed and not second.closed
    _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, first_reader.read)
    _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, lambda: _route(first))
    assert second_reader.read().source_facts["entity"] == owner.expected_room

    # One-service local session: closing the service closes only that session;
    # retrieval may not silently reopen it. A new attach is an explicit read.
    second_reader.close()
    assert second.closed and second_reader.closed
    _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, lambda: _route(second))
    third = host.attach(_SELECTION)
    last = host.attach(_SELECTION)
    third_reader, last_reader = _route(third), _route(last)
    assert third_reader.read().source_facts["publication_index"] == 1
    host.close()
    host.close()
    assert host.closed and third.closed and last.closed
    assert third_reader.closed and last_reader.closed
    for call in (third_reader.read, last_reader.read, lambda: host.attach(_SELECTION)):
        _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, call)
    # No host-side close implies World termination or mutation.
    assert runtime.runtime_entity_ref_is_current(owner.expected_room)
    assert runtime.read_room_temperature(ref).publication_index == 1


def test_native_owner_currentness_is_rechecked_at_attach_and_each_read():
    runtime, setup, (ref,) = _worlds()
    foreign, _, (foreign_ref,) = _worlds()
    owner = _owner(runtime, ref)
    foreign_selected = foreign.runtime_entity_ref(foreign.read_room_temperature(foreign_ref))
    with pytest.raises(RoomObservationRefusal, match="selected_room_not_current"):
        RoomTemperatureObservationOwner(runtime, foreign_selected)
    with pytest.raises(TypeError, match="actual selected observation owner"):
        create_room_temperature_read_host(owner.expected_room)

    built = []

    def open_reader():
        reader = _reader(owner)
        built.append(reader)
        return reader

    host = EmbeddedReadHost(_SELECTION, open_reader)
    # A wrong route never invokes the provider factory or owner read.
    _assert_refuses(
        ConsumerRefusalReason.UNSUPPORTED_CONTRACT,
        lambda: host.attach(replace(_SELECTION, contract_version="0.0")),
    )
    assert not built
    session = host.attach(_SELECTION)
    routed = _route(session)
    assert len(built) == 1 and not built[0].closed
    new, = runtime.apply_world_setup(setup).typed_platform_spawn_results
    assert new.materialized
    assert not runtime.runtime_entity_ref_is_current(owner.expected_room)
    _assert_refuses(ConsumerRefusalReason.OWNER_REFUSED, routed.read)
    _assert_refuses(ConsumerRefusalReason.OWNER_REFUSED, lambda: host.attach(_SELECTION))
    assert len(built) == 2 and built[1].closed and not built[0].closed
    # Failed attach retired just its failed new reader, not an unrelated one.
    assert not session.closed and not host.closed
    host.close()
    assert built[0].closed and session.closed and routed.closed


def test_prebound_result_does_not_rebind_to_a_new_completion():
    runtime, _, (ref,) = _worlds()
    initial = runtime.read_room_temperature(ref)
    runtime.runtime_episode_ref(initial)
    runtime.step_batch()
    result = runtime.runtime_result_ref(runtime.read_room_temperature(ref))
    host = create_room_temperature_read_host(_owner(runtime, ref, expected_result=result))
    first = host.attach(_SELECTION)
    reader = _route(first)
    facts = reader.read().source_facts
    assert facts["result"] == result and facts["request"] == result.request
    runtime.step_batch()
    _assert_refuses(ConsumerRefusalReason.OWNER_REFUSED, reader.read)
    _assert_refuses(ConsumerRefusalReason.OWNER_REFUSED, lambda: host.attach(_SELECTION))
    assert not runtime.runtime_result_ref_is_current(result)
    host.close()
    assert first.closed


def test_broken_owner_factory_is_not_interpreted_as_capability_admission(monkeypatch):
    runtime, _, (ref,) = _worlds()
    owner = _owner(runtime, ref)
    actual = _reader(owner)
    wrong = replace(_SELECTION, contract_version="other")
    host = EmbeddedReadHost(wrong, lambda: actual)
    with pytest.raises(RuntimeError, match="incompatible reader"):
        host.attach(wrong)
    assert actual.closed
    reused = _reader(owner)
    host = EmbeddedReadHost(_SELECTION, lambda: reused)
    first = host.attach(_SELECTION)
    with pytest.raises(RuntimeError, match="reused an active reader"):
        host.attach(_SELECTION)
    assert not reused.closed
    assert _route(first).read().source_facts["entity"] == owner.expected_room
    first.close()
    assert reused.closed
    with pytest.raises(RuntimeError, match="incompatible reader"):
        host.attach(_SELECTION)
    unexpected = _reader(owner)

    def broken_read():
        raise RuntimeError("unexpected owner implementation failure")

    monkeypatch.setattr(unexpected, "read", broken_read)
    host = EmbeddedReadHost(_SELECTION, lambda: unexpected)
    with pytest.raises(RuntimeError, match="unexpected owner implementation failure") as exc:
        host.attach(_SELECTION)
    assert not isinstance(exc.value, ConsumerRefusal) and unexpected.closed


@pytest.mark.parametrize('shared_fence', [False, True])
def test_close_revokes_all_routes_even_if_a_provider_close_fails(monkeypatch, shared_fence):
    runtime, _, (ref,) = _worlds()
    owner = _owner(runtime, ref)
    providers = []

    def open_reader():
        reader = _reader(owner)
        providers.append(reader)
        return reader

    fences = (owner.embedded_read_fence,) if shared_fence else ()
    host = EmbeddedReadHost(bindings=(EmbeddedReadBinding(_SELECTION, open_reader, owner_read_fences=fences),))
    one, two = host.attach(_SELECTION), host.attach(_SELECTION)
    reader_one, reader_two = _route(one), _route(two)

    def broken_close():
        raise RuntimeError("unexpected close failure")

    monkeypatch.setattr(providers[0], "close", broken_close)
    with pytest.raises(RuntimeError, match="unexpected close failure"):
        host.close()
    assert host.closed and one.closed and two.closed
    for reader in (reader_one, reader_two):
        assert reader.closed
        _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, reader.read)
    assert providers[1].closed
    assert runtime.runtime_entity_ref_is_current(owner.expected_room)
    if shared_fence:
        # Route-first revocation must not leave the owner guard acquired,
        # even when actual provider cleanup unexpectedly fails.
        peer = create_room_temperature_read_host(owner)
        try:
            assert _route(peer.attach(_SELECTION)).read().source_facts["entity"] == owner.expected_room
        finally:
            peer.close()


def test_closed_session_is_not_retained_by_open_host():
    runtime, _, (ref,) = _worlds()
    host = create_room_temperature_read_host(_owner(runtime, ref))
    closed_session = host.attach(_SELECTION)
    reference = weakref.ref(closed_session)
    closed_session.close()
    del closed_session
    gc.collect()
    assert reference() is None and not host.closed
    assert _route(host.attach(_SELECTION)).read().source_facts["publication_index"] == 0
    host.close()


def test_equal_contract_selections_do_not_merge_distinct_actual_owners():
    first_runtime, _, (ref,) = _worlds()
    second_runtime, _, (other_ref,) = _worlds()
    first_owner = _owner(first_runtime, ref)
    second_owner = _owner(second_runtime, other_ref)
    first_host = create_room_temperature_read_host(first_owner)
    second_host = create_room_temperature_read_host(second_owner)
    first, second = first_host.attach(_SELECTION), second_host.attach(_SELECTION)
    left, right = _route(first), _route(second)
    assert left.read().source_facts["entity"] == first_owner.expected_room
    assert right.read().source_facts["entity"] == second_owner.expected_room
    assert first_owner.expected_room != second_owner.expected_room
    first_host.close()
    assert first.closed and not second.closed and not second_host.closed
    assert right.read().source_facts["entity"] == second_owner.expected_room
    assert first_runtime.runtime_entity_ref_is_current(first_owner.expected_room)
    second_host.close()



def test_actual_shared_owner_cross_host_preflight_and_read_refuse_overlap(monkeypatch):
    runtime, _, (ref,) = _worlds()
    owner = _owner(runtime, ref)
    room_host = create_room_temperature_read_host(owner)
    time_host = create_room_time_facts_host(owner)
    time_session = time_host.attach(ROOM_TIME_FACTS_SERVICE)
    time_reader = _route(time_session, ROOM_TIME_FACTS_SERVICE)
    other_runtime, _, (other_ref,) = _worlds()
    other_owner = _owner(other_runtime, other_ref)
    other_host = create_room_temperature_read_host(other_owner)
    other_reader = _route(other_host.attach(_SELECTION))
    main_thread = get_ident()

    # The blocked thread must never enter the actual Native source; Native
    # thread migration and shared factory safety are not part of this proof.
    actual_time_init = RoomTimeFactsService.__init__
    actual_time_read = RoomTimeFactsService.read
    time_factory_threads = []
    time_read_threads = []

    def time_init(self, *args, **kwargs):
        time_factory_threads.append(get_ident())
        assert get_ident() == main_thread
        actual_time_init(self, *args, **kwargs)

    def time_read(self):
        time_read_threads.append(get_ident())
        assert get_ident() == main_thread
        return actual_time_read(self)

    monkeypatch.setattr(RoomTimeFactsService, "__init__", time_init)
    monkeypatch.setattr(RoomTimeFactsService, "read", time_read)
    actual_read = RoomTemperatureObservationOwner.read_selected
    exercise = [True]
    probes = []

    def actual_owner_probe(selected):
        if selected is owner and exercise[0]:
            exercise[0] = False
            calls = (
                lambda: time_host.attach(ROOM_TIME_FACTS_SERVICE),
                time_reader.read,
                time_session.close,
                time_host.close,
            )
            # Reentry and an overlapping thread are each refused before
            # factory/owner entry or any local teardown.
            for call in calls:
                _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_BUSY, call)
            results = []

            def overlapping():
                for call in calls:
                    try:
                        call()
                    except ConsumerRefusal as refusal:
                        results.append(refusal.reason)
                    except BaseException as failure:
                        results.append(failure)
                    else:
                        results.append(None)

            worker = Thread(target=overlapping, daemon=True)
            worker.start()
            worker.join(timeout=5)
            assert not worker.is_alive(), "overlap was queued instead of refused"
            assert results == [ConsumerRefusalReason.LOCAL_ACCESS_BUSY] * len(calls)
            assert not time_session.closed and not time_host.closed
            assert not time_factory_threads and not time_read_threads
            # Exact same contract across an independent actual owner is not
            # conflated into a process-global mutex.
            assert other_reader.read().source_facts["entity"] == other_owner.expected_room
            probes.append(True)
        return actual_read(selected)

    monkeypatch.setattr(RoomTemperatureObservationOwner, "read_selected", actual_owner_probe)
    try:
        room_session = room_host.attach(_SELECTION)
        assert probes == [True]
        exercise[0] = True
        assert _route(room_session).read().source_facts["entity"] == owner.expected_room
        assert probes == [True, True]
        # No queued work ran after the guard released. Explicit future work
        # reaches the real owner; read/attach/cleanup all remain usable.
        assert not time_factory_threads and not time_read_threads
        assert time_reader.read().selection == ROOM_TIME_FACTS_SERVICE
        next_session = time_host.attach(ROOM_TIME_FACTS_SERVICE)
        assert not next_session.closed and time_read_threads == [main_thread, main_thread]
        time_host.close()
        assert next_session.closed and time_session.closed and not room_session.closed
        assert _route(room_session).read().source_facts["entity"] == owner.expected_room
        runtime.resize(0)
        _assert_refuses(ConsumerRefusalReason.OWNER_REFUSED, _route(room_session).read)
    finally:
        room_host.close()
        time_host.close()
        other_host.close()


def test_multi_owner_guarded_expiry_and_teardown_are_all_or_none_on_busy(monkeypatch):
    from python.simulation import consumer_host

    first_runtime, _, (ref,) = _worlds()
    second_runtime, _, (other_ref,) = _worlds()
    first, second = _owner(first_runtime, ref), _owner(second_runtime, other_ref)
    clock = [100.0]
    monkeypatch.setattr(consumer_host, "monotonic", lambda: clock[0])
    scope = uuid4()
    first_binding = EmbeddedReadBinding(
        _SELECTION, lambda: _reader(first), owner_scope_id=scope,
        retained_read_limit=2, session_lifetime_seconds=5.0, owner_read_fences=(first.embedded_read_fence,),
    )
    second_binding = EmbeddedReadBinding(
        ROOM_TIME_FACTS_SERVICE,
        lambda: RoomTimeFactsService(
            second, contract_ref=ROOM_TIME_FACTS_SERVICE.contract_ref,
            contract_version=ROOM_TIME_FACTS_SERVICE.contract_version,
        ),
        owner_scope_id=scope, session_lifetime_seconds=5.0, owner_read_fences=(second.embedded_read_fence,),
    )
    host = EmbeddedReadHost(bindings=(first_binding, second_binding))
    # Same local label in a distinct host is neither authority nor a reason
    # to lock another owner. Binding one exact owner fence is the opt-in.
    another_host = EmbeddedReadHost(bindings=(first_binding,))
    a, b = host.available_scoped_selections()
    other_a, = another_host.available_scoped_selections()
    s1, s2 = host.attach(a), host.attach(b)
    r1, r2 = _route(s1), _route(s2, ROOM_TIME_FACTS_SERVICE)
    prepared = r1.prepare_read("guarded", correlation="actual")
    with first.embedded_read_fence.enter():
        _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_BUSY, lambda: r1.execute_read(prepared.reference))
        _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_BUSY, lambda: another_host.attach(other_a))
    assert r1.read_status(prepared.reference).state is LocalReadAttemptState.PREPARED
    returned = r1.execute_read(prepared.reference)
    assert returned.reading.source_facts["entity"] == first.expected_room

    try:
        with second.embedded_read_fence.enter():
            _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_BUSY, lambda: host.revoke_scope(a.scope))
            _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_BUSY, host.close)
            _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_BUSY, s2.close)
            assert not host.closed and not s1.closed and not s2.closed
            assert host.available_scoped_selections() == (a, b)
            # Partial acquisition of first's fence must have been unwound.
            assert _route(another_host.attach(other_a)).read().source_facts["entity"] == first.expected_room
            assert r1.read().source_facts["entity"] == first.expected_room
            clock[0] += 5
            # An exact valid attach first tries to reap ALL expired sessions.
            # It must not retire first's expired route before proving that
            # second's actual cleanup can start.
            _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_BUSY, lambda: host.attach(a))
            assert not s1.closed and not s2.closed
            with first.embedded_read_fence.enter():
                pass
        fresh = host.attach(a)
        assert s1.closed and s2.closed and not fresh.closed
        _assert_refuses(ConsumerRefusalReason.LOCAL_SESSION_EXPIRED, r1.read)
        _assert_refuses(ConsumerRefusalReason.LOCAL_SESSION_EXPIRED, r2.read)
        assert _route(fresh).read().source_facts["entity"] == first.expected_room
        latest_second = host.attach(b)
        host.revoke_scope(a.scope)
        assert fresh.closed and latest_second.closed and not host.closed
        assert first_runtime.runtime_entity_ref_is_current(first.expected_room)
        assert second_runtime.runtime_entity_ref_is_current(second.expected_room)
    finally:
        host.close()
        another_host.close()


def test_owner_read_fence_is_explicit_exact_and_not_transferable():
    runtime, _, (ref,) = _worlds()
    owner = _owner(runtime, ref)
    fence = owner.embedded_read_fence
    for clone in (copy, deepcopy):
        with pytest.raises(TypeError, match="not transferable"):
            clone(fence)
    for wrong in (None, [fence], (object(),), (owner.expected_room,)):
        with pytest.raises(TypeError, match="exact local read fence"):
            EmbeddedReadBinding(_SELECTION, lambda: _reader(owner), owner_read_fences=wrong)
    with pytest.raises(ValueError, match="duplicate embedded owner"):
        EmbeddedReadBinding(_SELECTION, lambda: _reader(owner), owner_read_fences=(fence, fence))


def test_owner_capacity_is_shared_across_actual_room_time_and_independent_hosts(monkeypatch):
    runtime, _, (ref,) = _worlds()
    owner = _owner(runtime, ref, embedded_read_session_limit=1)
    first_host = create_room_temperature_read_host(owner)
    time_host = create_room_time_facts_host(owner)
    another_room_host = create_room_temperature_read_host(owner)
    first = first_host.attach(_SELECTION)
    assert _route(first).read().source_facts["entity"] == owner.expected_room

    # Exact selected instance, not matching references, shares the quota.
    separate = _owner(runtime, ref, embedded_read_session_limit=1)
    separate_host = create_room_temperature_read_host(separate)
    separate_session = separate_host.attach(_SELECTION)
    assert _route(separate_session).read().source_facts["entity"] == owner.expected_room

    actual_factory = RoomTimeFactsService.__init__
    entered = []

    def time_factory(self, *args, **kwargs):
        entered.append(True)
        return actual_factory(self, *args, **kwargs)

    monkeypatch.setattr(RoomTimeFactsService, "__init__", time_factory)
    exhausted = ConsumerRefusalReason.LOCAL_SESSION_CAPACITY_REACHED
    try:
        _assert_refuses(exhausted, lambda: time_host.attach(ROOM_TIME_FACTS_SERVICE))
        _assert_refuses(exhausted, lambda: another_room_host.attach(_SELECTION))
        results = []

        def compete():
            try:
                time_host.attach(ROOM_TIME_FACTS_SERVICE)
            except ConsumerRefusal as error:
                results.append(error.reason)

        worker = Thread(target=compete, daemon=True)
        worker.start()
        worker.join(timeout=5)
        assert not worker.is_alive()
        assert results == [exhausted]
        assert entered == []  # refused before factory and any actual Native work
        with owner.embedded_read_fence.enter():
            _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_BUSY, lambda: first.close())
        _assert_refuses(exhausted, lambda: another_room_host.attach(_SELECTION))
        first.close()
        first.close()  # duplicate cleanup cannot return another route's quota
        time = time_host.attach(ROOM_TIME_FACTS_SERVICE)
        assert entered == [True]
        assert _route(time, ROOM_TIME_FACTS_SERVICE).read().selection == ROOM_TIME_FACTS_SERVICE
        _assert_refuses(exhausted, lambda: another_room_host.attach(_SELECTION))
        time_host.close()
        assert time.closed
        fresh = another_room_host.attach(_SELECTION)
        assert _route(fresh).read().source_facts["entity"] == owner.expected_room
    finally:
        first_host.close()
        time_host.close()
        another_room_host.close()
        separate_host.close()


def test_owner_capacity_returns_on_factory_preflight_expiry_and_cleanup_failure(monkeypatch):
    from python.simulation import consumer_host

    runtime, _, (ref,) = _worlds()
    owner = _owner(runtime, ref, embedded_read_session_limit=1)
    time_host = create_room_time_facts_host(owner)
    clock = [100.0]
    monkeypatch.setattr(consumer_host, "monotonic", lambda: clock[0])

    fault = ["factory"]

    def open_reader():
        if fault[0] == "factory":
            raise RuntimeError("factory failed")
        return _reader(owner)

    close = RoomTemperatureConsumerService.close
    read = RoomTemperatureConsumerService.read

    def read_fault(self):
        if fault[0] == "preflight":
            raise RuntimeError("actual preflight failed")
        return read(self)

    def close_fault(self):
        close(self)
        if fault[0] == "cleanup":
            raise RuntimeError("actual cleanup failed")

    monkeypatch.setattr(RoomTemperatureConsumerService, "read", read_fault)
    monkeypatch.setattr(RoomTemperatureConsumerService, "close", close_fault)
    host = EmbeddedReadHost(bindings=(EmbeddedReadBinding(
        _SELECTION, open_reader, owner_scope_id=uuid4(), owner_read_fences=(owner.embedded_read_fence,),
        session_lifetime_seconds=5.0,
    ),))
    scope, = host.available_scoped_selections()
    exhausted = ConsumerRefusalReason.LOCAL_SESSION_CAPACITY_REACHED

    def prove_capacity_returned():
        probe = time_host.attach(ROOM_TIME_FACTS_SERVICE)
        assert _route(probe, ROOM_TIME_FACTS_SERVICE).read().selection == ROOM_TIME_FACTS_SERVICE
        probe.close()

    try:
        with pytest.raises(RuntimeError, match="factory failed"):
            host.attach(scope)
        prove_capacity_returned()
        fault[0] = "preflight"
        with pytest.raises(RuntimeError, match="actual preflight failed"):
            host.attach(scope)
        fault[0] = ""
        prove_capacity_returned()

        first = host.attach(scope)
        _assert_refuses(exhausted, lambda: time_host.attach(ROOM_TIME_FACTS_SERVICE))
        clock[0] += 5
        # No implicit cleanup in another independently assembled Host.
        _assert_refuses(exhausted, lambda: time_host.attach(ROOM_TIME_FACTS_SERVICE))
        fresh = host.attach(scope)
        assert first.closed and not fresh.closed
        _assert_refuses(exhausted, lambda: time_host.attach(ROOM_TIME_FACTS_SERVICE))
        _assert_refuses(ConsumerRefusalReason.LOCAL_SESSION_EXPIRED, lambda: _route(first))
        fault[0] = "cleanup"
        with pytest.raises(RuntimeError, match="actual cleanup failed"):
            host.revoke_scope(scope.scope)
        assert fresh.closed
        assert host.available_scoped_selections() == ()
        fault[0] = ""
        # A revoked local route cannot retain a capacity slot even if provider
        # cleanup failed. The actual failure is still observable.
        prove_capacity_returned()
        assert runtime.runtime_entity_ref_is_current(owner.expected_room)
    finally:
        host.close()
        time_host.close()


def test_actual_multi_owner_attachment_capacity_is_all_or_none(monkeypatch):
    from echelon_forge_sdk.contracts.consumer_batch import ROOM_TEMPERATURE_BATCH_SERVICE
    from python.simulation.consumer_batch import (
        RoomTemperatureBatchReadService, create_room_temperature_batch_read_host,
    )

    runtime, _, refs = _worlds(count=2)
    first, second = (_owner(runtime, ref, embedded_read_session_limit=1) for ref in refs)
    batch = create_room_temperature_batch_read_host((first, second))
    left = create_room_temperature_read_host(first)
    right = create_room_temperature_read_host(second)
    right_session = right.attach(_SELECTION)
    actual_factory = RoomTemperatureBatchReadService.__init__
    entered = []

    def batch_factory(self, *args, **kwargs):
        entered.append(True)
        return actual_factory(self, *args, **kwargs)

    monkeypatch.setattr(RoomTemperatureBatchReadService, "__init__", batch_factory)
    exhausted = ConsumerRefusalReason.LOCAL_SESSION_CAPACITY_REACHED
    try:
        # First owner slot has space, second does not. All reservations must
        # unwind without invoking the batch factory or preflight.
        _assert_refuses(exhausted, lambda: batch.attach(ROOM_TEMPERATURE_BATCH_SERVICE))
        assert entered == []
        left_session = left.attach(_SELECTION)
        assert _route(left_session).read().source_facts["entity"] == first.expected_room
        left_session.close()
        right_session.close()

        batch_session = batch.attach(ROOM_TEMPERATURE_BATCH_SERVICE)
        actual = _route(batch_session, ROOM_TEMPERATURE_BATCH_SERVICE).read()
        assert entered == [True]
        assert actual.values.shape == (2, 2)
        assert all(member.publication is not None for member in actual.members)
        _assert_refuses(exhausted, lambda: left.attach(_SELECTION))
        _assert_refuses(exhausted, lambda: right.attach(_SELECTION))
        batch.close()
        assert batch_session.closed
        assert _route(left.attach(_SELECTION)).read().source_facts["entity"] == first.expected_room
        assert _route(right.attach(_SELECTION)).read().source_facts["entity"] == second.expected_room
    finally:
        batch.close()
        left.close()
        right.close()


@pytest.mark.parametrize("limit", [0, -1, True, 1.5, "1"])
def test_selected_owner_requires_positive_exact_capacity(limit):
    runtime, _, (ref,) = _worlds()
    with pytest.raises(ValueError, match="positive selected owner active-session limit"):
        _owner(runtime, ref, embedded_read_session_limit=limit)
