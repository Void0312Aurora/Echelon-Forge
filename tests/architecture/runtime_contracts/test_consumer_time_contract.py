"""Passive selected time facts and grant linkage, independent of Native."""

from dataclasses import FrozenInstanceError, replace

import pytest

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_completion import SelectedRuntimeStep
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection
from echelon_forge_sdk.contracts.consumer_publication import ROOM_TEMPERATURE_PUBLICATION_SERVICE, PublicationCursor, PublicationSource
from echelon_forge_sdk.contracts.consumer_time import (
    ROOM_STEP_CONTROL_SERVICE,
    ROOM_TIME_FACTS_SERVICE,
    ROOM_TIME_FACTS_V2_SERVICE,
    SelectedRoomFixedStepGrant,
    SelectedTimeFacts,
)
from tests.architecture.runtime_contracts.test_consumer_completion_contract import _selected


def _facts(sequence=8, generation=2, publication_index=0):
    native = _selected(sequence, generation)
    source = PublicationSource(ROOM_TEMPERATURE_PUBLICATION_SERVICE, native.entity_ref.selection, native.entity_ref.data)
    return SelectedTimeFacts(
        ROOM_TIME_FACTS_SERVICE, PublicationCursor(source, publication_index), 0.25,
        None if publication_index == 0 else 0.125,
    )


def test_selected_time_facts_distinguish_cadence_observed_interval_and_elapsed_clock():
    initial = _facts()
    assert initial.configured_step_seconds == 0.25
    assert initial.last_publication_interval_seconds is None
    assert initial.simulation_time_seconds is None and initial.world_step_index is None
    later = _facts(publication_index=2)
    assert later.configured_step_seconds == 0.25
    assert later.last_publication_interval_seconds == 0.125
    # Even if the publication index could be multiplied, it isn't World time.
    assert later.simulation_time_seconds is None and later.world_step_index is None
    assert replace(initial, simulation_time_seconds=0.0).simulation_time_seconds == 0.0
    # The passive shape does not derive the actual clock from the publication
    # index, configured cadence, or last interval.
    assert replace(later, simulation_time_seconds=0.75).simulation_time_seconds == 0.75
    for bad in (True, -0.25, float("nan"), float("inf"), 1):
        with pytest.raises(ValueError):
            replace(later, simulation_time_seconds=bad)
    with pytest.raises(FrozenInstanceError):
        later.configured_step_seconds = 0.5
    for bad in (True, 0.0, -0.25, float("nan"), float("inf"), 1):
        with pytest.raises(ValueError):
            replace(later, configured_step_seconds=bad)
        with pytest.raises(ValueError):
            replace(later, last_publication_interval_seconds=bad)
    for changes in (
        {"last_publication_interval_seconds": None},
        {"world_step_index": 2},
    ):
        with pytest.raises(ValueError):
            replace(later, **changes)
    with pytest.raises(ValueError):
        replace(initial, last_publication_interval_seconds=0.25)
    with pytest.raises(TypeError):
        replace(initial, selection=initial.publication_cursor.source.selection)


def test_other_time_contract_shape_can_represent_actual_zero_without_ascribing_owner_support():
    selected = _facts()
    # Passive shape only, no concrete producer or supported capability inferred.
    alternative = replace(
        selected,
        selection=ConsumerServiceSelection(ConsumerCapabilityFamily.DYNAMICS_TIME, "example.actual_clock", "1"),
        simulation_time_seconds=0.0, world_step_index=0,
    )
    assert alternative.simulation_time_seconds == 0.0 and alternative.world_step_index == 0
    for bad in (True, -1.0, float("inf")):
        with pytest.raises(ValueError):
            replace(alternative, simulation_time_seconds=bad)
    for bad in (True, -1, 1 << 64):
        with pytest.raises(ValueError):
            replace(alternative, world_step_index=bad)


def test_versioned_room_facts_can_express_known_or_unknown_committed_position_without_grant():
    versioned = replace(_facts(), selection=ROOM_TIME_FACTS_V2_SERVICE, simulation_time_seconds=2.5)
    assert versioned.world_step_index is None
    # No constraint equates a room publication index with a World position.
    known = replace(versioned, world_step_index=7)
    assert known.world_step_index == 7 and known.publication_cursor.publication_index == 0
    for invalid in (True, -1, 1 << 64, 1.25):
        with pytest.raises(ValueError):
            replace(versioned, world_step_index=invalid)
    with pytest.raises(ValueError, match="World step index"):
        replace(known, selection=ROOM_TIME_FACTS_SERVICE)
    with pytest.raises(ValueError):
        replace(known, last_publication_interval_seconds=0.25)
    selected = _selected()
    with pytest.raises(ValueError, match="selected room time facts"):
        SelectedRoomFixedStepGrant(
            ROOM_STEP_CONTROL_SERVICE, known,
            SelectedRuntimeStep(selected.entity_ref, selected.request_ref, 0),
        )


def test_fixed_step_grant_cross_checks_exact_actual_source_and_prior_index():
    native = _selected()
    before = _facts()
    admitted = SelectedRuntimeStep(native.entity_ref, native.request_ref, 0)
    grant = SelectedRoomFixedStepGrant(ROOM_STEP_CONTROL_SERVICE, before, admitted)
    assert grant.before == before and grant.admitted_step == admitted
    with pytest.raises(ValueError, match="exact prior publication"):
        replace(grant, before=_facts(publication_index=1))
    with pytest.raises(ValueError, match="exact prior publication"):
        replace(grant, before=_facts(generation=3))
    with pytest.raises(ValueError):
        replace(grant, selection=ROOM_TIME_FACTS_SERVICE)
    with pytest.raises(TypeError):
        replace(grant, admitted_step=None)
