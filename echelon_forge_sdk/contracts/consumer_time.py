"""Selected time facts and bounded explicit fixed-step control declarations.

No SDK clock, scheduler, controller authority, time extrapolation or arbitrary
operation command is created by these passive values and protocols.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Protocol, TypeVar, runtime_checkable

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_completion import SelectedRuntimeStep
from echelon_forge_sdk.contracts.consumer_host import ConsumerService, ConsumerServiceSelection
from echelon_forge_sdk.contracts.consumer_publication import (
    ROOM_TEMPERATURE_PUBLICATION_SERVICE,
    PublicationCursor,
)


ROOM_TIME_FACTS_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.DYNAMICS_TIME,
    "ef.runtime.ordinary_room_temperature.time_facts",
    "1",
)
# A separate negotiated version, not a change to the legacy v1 response.
ROOM_TIME_FACTS_V2_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.DYNAMICS_TIME,
    ROOM_TIME_FACTS_SERVICE.contract_ref,
    "2",
)
ROOM_STEP_CONTROL_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.DYNAMICS_TIME,
    "ef.runtime.ordinary_room_temperature.fixed_step_control",
    "1",
)


class TimeControlRefusalCode(str, Enum):
    INVALID_EXPECTATION = "invalid_expectation"
    WRONG_TIME_SCOPE = "wrong_time_scope"
    TIME_EXPECTATION_CHANGED = "time_expectation_changed"


class TimeControlRefusal(ValueError):
    """Selected time precondition refusal; not a fabricated execution outcome."""

    def __init__(self, code: TimeControlRefusalCode) -> None:
        if type(code) is not TimeControlRefusalCode:
            raise TypeError("expected TimeControlRefusalCode")
        self.code = code
        super().__init__(code.value)


def _positive_seconds(value: float) -> None:
    if type(value) is not float or not math.isfinite(value) or value <= 0.0:
        raise ValueError("expected finite positive seconds")


@dataclass(frozen=True)
class SelectedTimeFacts:
    """One actual selected source's time/cadence facts.

    The configured fixed-step interval is not the measured interval of its
    most recent publication. A source publication index is not a World step
    or elapsed simulation time. Missing owner clock facts are explicit None,
    never a synthesized zero or computed index times cadence.
    """

    selection: ConsumerServiceSelection
    publication_cursor: PublicationCursor
    configured_step_seconds: float
    last_publication_interval_seconds: float | None
    simulation_time_seconds: float | None = None
    world_step_index: int | None = None

    def __post_init__(self) -> None:
        if (
            type(self.selection) is not ConsumerServiceSelection
            or self.selection.family is not ConsumerCapabilityFamily.DYNAMICS_TIME
        ):
            raise TypeError("expected exact Dynamics/time service selection")
        if type(self.publication_cursor) is not PublicationCursor:
            raise TypeError("expected exact owner publication cursor")
        _positive_seconds(self.configured_step_seconds)
        if self.last_publication_interval_seconds is not None:
            _positive_seconds(self.last_publication_interval_seconds)
        if self.simulation_time_seconds is not None and (
            type(self.simulation_time_seconds) is not float
            or not math.isfinite(self.simulation_time_seconds)
            or self.simulation_time_seconds < 0.0
        ):
            raise ValueError("expected finite nonnegative actual simulation time")
        if self.world_step_index is not None and (
            type(self.world_step_index) is not int or not 0 <= self.world_step_index < (1 << 64)
        ):
            raise ValueError("expected uint64 actual World step")

        if self.selection in (ROOM_TIME_FACTS_SERVICE, ROOM_TIME_FACTS_V2_SERVICE):
            source = self.publication_cursor.source
            if source.selection != ROOM_TEMPERATURE_PUBLICATION_SERVICE or source.identity.kind != "runtime_entity_ref":
                raise ValueError("expected exact selected room publication source")
            if (self.publication_cursor.publication_index == 0) != (self.last_publication_interval_seconds is None):
                raise ValueError("room initial publication interval must be unavailable, later interval present")
            if self.selection == ROOM_TIME_FACTS_SERVICE and self.world_step_index is not None:
                raise ValueError("the selected room time v1 contract does not supply a World step index")


@dataclass(frozen=True)
class SelectedRoomFixedStepGrant:
    """Passive evidence of one actual Native pre-effect reservation.

    This view links the exact earlier time facts with the already issued
    owner request. It cannot acquire another admission or execute a request.
    """

    selection: ConsumerServiceSelection
    before: SelectedTimeFacts
    admitted_step: SelectedRuntimeStep

    def __post_init__(self) -> None:
        if type(self.selection) is not ConsumerServiceSelection or self.selection != ROOM_STEP_CONTROL_SERVICE:
            raise ValueError("expected exact selected fixed-step control contract")
        if type(self.before) is not SelectedTimeFacts or self.before.selection != ROOM_TIME_FACTS_SERVICE:
            raise ValueError("expected exact selected room time facts")
        if type(self.admitted_step) is not SelectedRuntimeStep:
            raise TypeError("expected actual selected runtime step evidence")
        cursor = self.before.publication_cursor
        native = self.admitted_step.entity_ref
        if (
            cursor.source.identity != native.selection or cursor.source.identity_bytes != native.data
            or cursor.publication_index != self.admitted_step.before_publication_index
        ):
            raise ValueError("fixed-step grant does not match exact prior publication")


_FactsT = TypeVar("_FactsT", covariant=True)
_GrantT = TypeVar("_GrantT", covariant=True)
_StatusT = TypeVar("_StatusT", covariant=True)


@runtime_checkable
class SelectedTimeFactsAccess(ConsumerService, Protocol[_FactsT]):
    """Independently selected read-only time facts, not time control."""

    @property
    def contract_ref(self) -> str: ...

    @property
    def contract_version(self) -> str: ...

    @property
    def closed(self) -> bool: ...

    def read(self) -> _FactsT: ...

    def close(self) -> None: ...


@runtime_checkable
class SelectedFixedStepControlAccess(ConsumerService, Protocol[_GrantT, _StatusT]):
    """One owner-granted fixed-step request, not a general scheduler.

    Admission is a separate trusted owner operation. Status is owner-observed;
    repeated execution must not run a second step for the admitted request.
    """

    @property
    def contract_ref(self) -> str: ...

    @property
    def contract_version(self) -> str: ...

    @property
    def grant(self) -> _GrantT: ...

    @property
    def closed(self) -> bool: ...

    def read_status(self) -> _StatusT: ...

    def execute(self) -> _StatusT: ...

    def cancel_before_execution(self) -> _StatusT: ...

    def release(self) -> _StatusT:
        """Revoke exact held control and return its final detached status."""
        ...

    def close(self) -> None:
        """Idempotently revoke held control, not the underlying World owner."""
        ...
