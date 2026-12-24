"""Actual neutral selected owner through a trusted embedded Host/session route."""
from __future__ import annotations

from dataclasses import replace
import gc
import weakref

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
from python.simulation.consumer_host import EmbeddedReadHost  # noqa: E402
from python.simulation.consumer_room import (  # noqa: E402
    RoomTemperatureConsumerService,
    create_room_temperature_read_host,
)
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


def test_close_revokes_all_routes_even_if_a_provider_close_fails(monkeypatch):
    runtime, _, (ref,) = _worlds()
    owner = _owner(runtime, ref)
    providers = []

    def open_reader():
        reader = _reader(owner)
        providers.append(reader)
        return reader

    host = EmbeddedReadHost(_SELECTION, open_reader)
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
