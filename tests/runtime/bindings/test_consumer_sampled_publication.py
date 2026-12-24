"""Bounded actual Native observation retention; not reliable Native events."""

from __future__ import annotations

from dataclasses import replace

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402

from echelon_forge_sdk.contracts.consumer_capabilities import (  # noqa: E402
    ConsumerCapabilityFamily,
    ConsumerDeploymentMode,
)
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason  # noqa: E402
from echelon_forge_sdk.contracts.consumer_publication import PublicationProgress  # noqa: E402
from echelon_forge_sdk.contracts.consumer_sampled_publication import (  # noqa: E402
    ROOM_TEMPERATURE_SAMPLED_PUBLICATION_SERVICE,
    SampledPublicationAccess,
    SampledPublicationCursor,
    SampledPublicationRefusal,
    SampledPublicationRefusalCode,
)
from python.simulation.consumer_publication import RoomTemperatureLatestPublicationAccess  # noqa: E402
from python.simulation.consumer_sampled_publication import RoomTemperatureSampledPublicationOwner  # noqa: E402
from python.simulation.room_temperature_observation import RoomTemperatureObservationOwner  # noqa: E402
from tests.runtime.bindings.consumer_neutral_owner_fixtures import _worlds  # noqa: E402


def _owner(runtime, ref):
    return RoomTemperatureObservationOwner(runtime, runtime.runtime_entity_ref(runtime.read_room_temperature(ref)))


def _subscribe(owner, *, contract_ref=ROOM_TEMPERATURE_SAMPLED_PUBLICATION_SERVICE.contract_ref, version="1"):
    return owner.subscribe(contract_ref=contract_ref, contract_version=version)


def _indices(page):
    return tuple(row.position.cursor.publication_index for row in page.publications)


def _verify_actual_sample(sample, native):
    assert (
        sample.temperature_kelvin, sample.source_publication_interval_seconds, sample.binding_id,
        sample.graph_identity_digest, sample.parameter_overrides_sha256, sample.identity_digest,
    ) == (
        native.source_temperature_kelvin, native.source_publication_interval_seconds, native.binding_id,
        native.graph_identity_digest, native.parameter_overrides_sha256, native.identity_digest,
    )
    assert sample.position.cursor.publication_index == native.publication_index


def _refuses(access, code, *, limit=1, after=None):
    with pytest.raises(SampledPublicationRefusal) as exc:
        access.read_retained(limit=limit, after=after)
    assert exc.value.code is code


def test_actual_owner_explicit_samples_repeat_and_gap_with_independent_pulls():
    runtime, _, (ref,) = _worlds()
    native_owner = _owner(runtime, ref)
    owner = RoomTemperatureSampledPublicationOwner(native_owner, capacity=3)
    first, other = _subscribe(owner), _subscribe(owner)
    assert isinstance(first, SampledPublicationAccess)
    assert first.family is ConsumerCapabilityFamily.SNAPSHOT_EVENTS_STREAMING
    assert first.deployment_mode is ConsumerDeploymentMode.EMBEDDED
    assert first.read_retained(limit=2).next_cursor is None
    assert not other.read_retained(limit=1).has_more

    zero = owner.sample()
    original = runtime.read_room_temperature(ref)
    assert owner.sample() == zero
    page = first.read_retained(limit=2)
    assert _indices(page) == (0,)
    assert page.next_cursor == page.oldest_retained == page.newest_retained == zero
    assert page.evicted_sample_count == 0
    assert page.publications[0].position.progress is PublicationProgress.BASELINE
    assert not page.has_more
    _verify_actual_sample(page.publications[0], original)

    # Native progression does not implicitly populate retention, and pull
    # never advances Native or samples its unsampled latest publication.
    runtime.step_batch()
    assert _indices(other.read_retained(limit=2)) == (0,)
    one = owner.sample()
    one_native = runtime.read_room_temperature(ref)
    runtime.step_batch()
    runtime.step_batch()
    assert first.read_retained(limit=99, after=one).publications == ()
    assert runtime.read_room_temperature(ref).publication_index == 3
    three = owner.sample()
    three_native = runtime.read_room_temperature(ref)
    assert owner.sample() == three

    first_page = first.read_retained(limit=2)
    assert _indices(first_page) == (0, 1)
    assert first_page.has_more
    assert first_page.next_cursor == one
    assert first_page.newest_retained == three
    assert first_page.evicted_sample_count == 0
    assert first_page.publications[1].position.progress is PublicationProgress.NEXT
    _verify_actual_sample(first_page.publications[1], one_native)
    later = first.read_retained(limit=2, after=one)
    assert _indices(later) == (3,)
    assert later.publications[0].position.progress is PublicationProgress.GAP
    assert later.publications[0].position.skipped_publication_count == 1
    _verify_actual_sample(later.publications[0], three_native)
    assert first.read_retained(limit=2, after=one) == later
    # The cursor is explicit, replayable while retained, and can be used by
    # independent subscriptions of the same trusted selected history.
    assert other.read_retained(limit=2, after=one) == later
    assert _indices(other.read_retained(limit=99)) == (0, 1, 3)
    assert first.read_retained(limit=1, after=three).next_cursor == three
    assert not first.read_retained(limit=1, after=three).has_more

    first.close()
    first.close()
    with pytest.raises(ConsumerRefusal) as exc:
        first.read_retained(limit=1)
    assert exc.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    assert first.closed and not other.closed and not owner.closed
    assert _indices(other.read_retained(limit=99)) == (0, 1, 3)
    owner.close()
    owner.close()
    assert other.closed
    assert runtime.runtime_entity_ref_is_current(native_owner.expected_room)
    for action in (lambda: other.read_retained(limit=1), owner.sample, lambda: _subscribe(owner)):
        with pytest.raises(ConsumerRefusal) as exc:
            action()
        assert exc.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    assert _indices(first_page) == (0, 1)  # detached pages survive as historical data


def test_exact_cursor_eviction_missing_future_scope_and_explicit_resync():
    runtime, _, (ref,) = _worlds()
    selected = _owner(runtime, ref)
    owner = RoomTemperatureSampledPublicationOwner(selected, capacity=2)
    early, late = _subscribe(owner), _subscribe(owner)
    empty = early.read_retained(limit=1)
    forged_empty = SampledPublicationCursor(empty.scope, 0)
    _refuses(early, SampledPublicationRefusalCode.CURSOR_NOT_RETAINED, after=forged_empty)
    for invalid in (0, -1, True, 1.5, "1"):
        _refuses(early, SampledPublicationRefusalCode.INVALID_LIMIT, limit=invalid)
    zero = owner.sample()
    runtime.step_batch()
    runtime.step_batch()
    two = owner.sample()
    assert early.read_retained(limit=1).next_cursor == zero
    _refuses(early, SampledPublicationRefusalCode.INVALID_CURSOR, after={"publication_index": 0})
    _refuses(early, SampledPublicationRefusalCode.CURSOR_NOT_RETAINED,
             after=replace(zero, publication_index=1))
    _refuses(early, SampledPublicationRefusalCode.CURSOR_AHEAD_OF_RETENTION,
             after=replace(two, publication_index=3))

    runtime.step_batch()
    three = owner.sample()
    assert owner.sample() == three
    resumed = late.read_retained(limit=2, after=two)
    assert _indices(resumed) == (3,)
    assert resumed.evicted_sample_count == 1
    assert resumed.oldest_retained == two
    _refuses(early, SampledPublicationRefusalCode.CURSOR_EXPIRED, after=zero)
    # No automatic fast-forward after overflow. Explicit baseline is resync
    # to what is still retained and does not claim preceding coverage.
    baseline = early.read_retained(limit=2, after=None)
    assert _indices(baseline) == (2, 3)
    assert baseline.publications[0].position.skipped_publication_count is None
    assert baseline.evicted_sample_count == 1

    another_buffer = RoomTemperatureSampledPublicationOwner(selected, capacity=1)
    fresh = _subscribe(another_buffer)
    other_three = another_buffer.sample()
    assert other_three.source_cursor == three.source_cursor
    assert other_three != three
    _refuses(fresh, SampledPublicationRefusalCode.WRONG_CURSOR_SCOPE, after=three)
    _refuses(early, SampledPublicationRefusalCode.WRONG_CURSOR_SCOPE, after=other_three)

    foreign_runtime, _, (foreign_ref,) = _worlds()
    foreign = RoomTemperatureSampledPublicationOwner(_owner(foreign_runtime, foreign_ref), capacity=1)
    foreign_cursor = foreign.sample()
    _refuses(early, SampledPublicationRefusalCode.WRONG_CURSOR_SCOPE, after=foreign_cursor)
    # Even a forged matching retention UUID cannot replace exact owner source.
    _refuses(early, SampledPublicationRefusalCode.WRONG_CURSOR_SCOPE, after=replace(
        foreign_cursor, scope=replace(foreign_cursor.scope, generation=three.scope.generation),
    ))


def test_retention_cannot_outlive_selected_native_source():
    runtime, setup, (ref,) = _worlds()
    owner = RoomTemperatureSampledPublicationOwner(_owner(runtime, ref), capacity=2)
    subscription = _subscribe(owner)
    zero = owner.sample()
    runtime.step_batch()
    owner.sample()
    detached = subscription.read_retained(limit=2)
    new_room, = runtime.apply_world_setup(setup).typed_platform_spawn_results
    local = ef_py.WorldEntityRef()
    local.world_index = new_room.world_index
    local.entity_id = new_room.entity_id
    fresh_owner = RoomTemperatureSampledPublicationOwner(_owner(runtime, local), capacity=2)
    fresh = _subscribe(fresh_owner)
    assert fresh_owner.sample().publication_index == 0
    _refuses(fresh, SampledPublicationRefusalCode.WRONG_CURSOR_SCOPE, after=zero)
    for action in (owner.sample, lambda: subscription.read_retained(limit=2),
                   lambda: subscription.read_retained(limit=1, after=zero), lambda: _subscribe(owner)):
        with pytest.raises(ConsumerRefusal) as exc:
            action()
        assert exc.value.reason is ConsumerRefusalReason.OWNER_REFUSED
        assert exc.value.diagnostic == "room_observation.selected_room_not_current"
    assert _indices(detached) == (0, 1)
    runtime.resize(0)
    with pytest.raises(ConsumerRefusal) as exc:
        fresh.read_retained(limit=1)
    assert exc.value.reason is ConsumerRefusalReason.OWNER_REFUSED


def test_conflicting_duplicate_sample_refuses_without_append_or_eviction(monkeypatch):
    runtime, _, (ref,) = _worlds()
    owner = RoomTemperatureSampledPublicationOwner(_owner(runtime, ref), capacity=1)
    access = _subscribe(owner)
    zero = owner.sample()
    baseline = access.read_retained(limit=1)
    original_read = RoomTemperatureLatestPublicationAccess.read_latest

    def conflicting_read(reader, **kwargs):
        actual = original_read(reader, **kwargs)
        return replace(actual, temperature_kelvin=actual.temperature_kelvin + 1.0)

    # Fault-injection only; actual selected source is still the real Native
    # owner. No inference that Native produces ambiguous same-index data.
    monkeypatch.setattr(RoomTemperatureLatestPublicationAccess, "read_latest", conflicting_read)
    with pytest.raises(SampledPublicationRefusal) as exc:
        owner.sample()
    assert exc.value.code is SampledPublicationRefusalCode.CONFLICTING_SAMPLE
    assert access.read_retained(limit=1) == baseline
    assert access.read_retained(limit=1, after=zero).evicted_sample_count == 0


def test_exact_contract_capacity_and_room_only_owner_selection():
    runtime, _, (ref,) = _worlds()
    selected = _owner(runtime, ref)
    for capacity in (0, -1, True, 1.5, "1"):
        with pytest.raises(ValueError):
            RoomTemperatureSampledPublicationOwner(selected, capacity=capacity)
    owner = RoomTemperatureSampledPublicationOwner(selected, capacity=1)
    for contract, version in (("other", "1"), (ROOM_TEMPERATURE_SAMPLED_PUBLICATION_SERVICE.contract_ref, "2")):
        with pytest.raises(ConsumerRefusal) as exc:
            _subscribe(owner, contract_ref=contract, version=version)
        assert exc.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT
    runtime.runtime_episode_ref(runtime.read_room_temperature(ref))
    runtime.step_batch()
    readout = runtime.read_room_temperature(ref)
    pinned = RoomTemperatureObservationOwner(
        runtime, runtime.runtime_entity_ref(readout), expected_result=runtime.runtime_result_ref(readout),
    )
    with pytest.raises(ConsumerRefusal) as exc:
        RoomTemperatureSampledPublicationOwner(pinned, capacity=2)
    assert exc.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT


def test_first_nonzero_sample_and_single_record_capacity_do_not_claim_earlier_coverage():
    runtime, _, (ref,) = _worlds()
    owner = RoomTemperatureSampledPublicationOwner(_owner(runtime, ref), capacity=1)
    access = _subscribe(owner)
    runtime.step_batch()
    runtime.step_batch()
    assert access.read_retained(limit=1).publications == ()
    two = owner.sample()
    baseline = access.read_retained(limit=1)
    assert _indices(baseline) == (2,)
    assert baseline.evicted_sample_count == 0
    assert baseline.publications[0].position.skipped_publication_count is None
    runtime.step_batch()
    three = owner.sample()
    assert owner.sample() == three
    _refuses(access, SampledPublicationRefusalCode.CURSOR_EXPIRED, after=two)
    renewed = access.read_retained(limit=2)
    assert _indices(renewed) == (3,)
    assert renewed.evicted_sample_count == 1
    assert renewed.publications[0].position.skipped_publication_count is None
