"""Pure detached bounded-retention declarations and position validation."""

from dataclasses import FrozenInstanceError, replace
from uuid import uuid4

import pytest

from echelon_forge_sdk.contracts.consumer_publication import PublicationPosition, RoomTemperaturePublication
from echelon_forge_sdk.contracts.consumer_sampled_publication import (
    ROOM_TEMPERATURE_SAMPLED_PUBLICATION_SERVICE,
    RoomTemperatureSampledPublicationPage,
    SampledPublicationCursor,
    SampledPublicationScope,
)
from tests.architecture.runtime_contracts.test_consumer_latest_publication_contract import _source


def _scope():
    return SampledPublicationScope(ROOM_TEMPERATURE_SAMPLED_PUBLICATION_SERVICE, _source(), uuid4())


def _sample(position, *, prior=None):
    return RoomTemperaturePublication(
        PublicationPosition(prior.source_cursor if prior is not None else None, position.source_cursor),
        285.15,
        None if position.publication_index == 0 else 0.25,
        "ordinary-room",
        "0" * 64,
        "1" * 64,
        "2" * 64,
    )


def test_detached_retention_identifies_exact_source_service_and_generation():
    scope = _scope()
    cursor = SampledPublicationCursor(scope, 0)
    assert cursor.source_cursor.source == scope.source
    assert replace(cursor, scope=replace(scope, generation=uuid4())) != cursor
    with pytest.raises(FrozenInstanceError):
        scope.generation = uuid4()
    for invalid in (-1, True, 0.5, "1", 1 << 64):
        with pytest.raises(ValueError):
            SampledPublicationCursor(scope, invalid)
    with pytest.raises(TypeError):
        replace(scope, generation=str(scope.generation))


def test_page_baseline_and_resume_are_not_acknowledgements_or_gap_records():
    scope = _scope()
    zero, two, three = (SampledPublicationCursor(scope, idx) for idx in (0, 2, 3))
    empty = RoomTemperatureSampledPublicationPage(scope, None, None, None, (), 0)
    assert empty.next_cursor is None and not empty.has_more
    first = RoomTemperatureSampledPublicationPage(scope, None, zero, three, (_sample(zero), _sample(two, prior=zero)), 0)
    assert first.next_cursor == two and first.has_more
    assert first.publications[1].position.skipped_publication_count == 1
    after = RoomTemperatureSampledPublicationPage(scope, two, zero, three, (_sample(three, prior=two),), 0)
    assert after.next_cursor == three and not after.has_more
    at_end = RoomTemperatureSampledPublicationPage(scope, three, zero, three, (), 0)
    assert at_end.next_cursor == three and not at_end.has_more
    expired_baseline = RoomTemperatureSampledPublicationPage(scope, None, two, three, (_sample(two),), 1)
    assert expired_baseline.publications[0].position.skipped_publication_count is None
    assert expired_baseline.evicted_sample_count == 1


def test_page_rejects_inconsistent_bounds_scope_order_and_incomplete_baselines():
    scope = _scope()
    zero, one, two = (SampledPublicationCursor(scope, index) for index in range(3))
    page = RoomTemperatureSampledPublicationPage(scope, None, zero, two, (_sample(zero), _sample(one, prior=zero)), 0)
    for changes in (
        {"newest_retained": None}, {"oldest_retained": two, "newest_retained": zero},
        {"oldest_retained": replace(zero, scope=replace(scope, generation=uuid4()))},
        {"publications": (_sample(one),)}, {"publications": ()},
        {"publications": (_sample(zero), _sample(zero, prior=zero))},
        {"publications": (_sample(zero), _sample(two))},
        {"prior": two}, {"evicted_sample_count": -1}, {"evicted_sample_count": True},
        {"evicted_sample_count": 1},
        {"scope": replace(scope, selection=scope.source.selection)},
    ):
        with pytest.raises(ValueError):
            replace(page, **changes)
    with pytest.raises(TypeError):
        replace(page, publications=list(page.publications))
    with pytest.raises(ValueError):
        RoomTemperatureSampledPublicationPage(scope, None, None, None, (), 1)
