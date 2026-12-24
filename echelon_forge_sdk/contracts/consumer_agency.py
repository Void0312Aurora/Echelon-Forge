"""Detached selected Agency member admission and declared Policy interface facts.

These value descriptions convey neither owner admission nor action authority.
The actual consuming owner checks its held member and resource references.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from math import isfinite
from uuid import UUID

from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection, LocalOwnerServiceSelection
from echelon_forge_sdk.contracts.runtime_identity_projection import DIGEST_PROFILE, is_runtime_identity_sha256


AGENCY_MEMBER_ADMISSION_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.AGENCY_POLICY_TASKING, "ef.agency.selected_member_admission", "1",
)


def _text(value: str) -> None:
    if type(value) is not str or not value.strip():
        raise ValueError("expected nonempty Agency description text")


def _nonnegative(value: int) -> None:
    if type(value) is not int or value < 0:
        raise ValueError("expected nonnegative Agency descriptor integer")


@dataclass(frozen=True)
class AgencyMemberSource:
    """One prebound local service, actual owner generation and member/resource selection.

    This detached source identifies the description's selection, not a live
    member handle, locator, privilege or Native World.
    """

    scope: LocalOwnerServiceSelection
    owner_generation: UUID
    agent_id: str
    reset_index: int
    descriptor_pin: ContentPin
    artifact_pin: ContentPin

    def __post_init__(self) -> None:
        if type(self.scope) is not LocalOwnerServiceSelection or self.scope.selection != AGENCY_MEMBER_ADMISSION_SERVICE:
            raise ValueError("expected exact scoped Agency admission service")
        if type(self.owner_generation) is not UUID:
            raise TypeError("expected selected owner generation")
        _text(self.agent_id)
        if type(self.reset_index) is not int or self.reset_index <= 0:
            raise ValueError("expected positive member reset index")
        if any(
            type(pin) is not ContentPin or pin.profile != DIGEST_PROFILE or not is_runtime_identity_sha256(pin.digest)
            for pin in (self.descriptor_pin, self.artifact_pin)
        ):
            raise ValueError("expected exact raw Policy resource pins")


@dataclass(frozen=True)
class ObservationFieldDescription:
    """Declared field shape/semantics; not a visible or current observation."""

    name: str
    schema: str
    shape: tuple[int, ...]
    unit: str | None
    source_layer: str
    frame: str | None

    def __post_init__(self) -> None:
        _text(self.name)
        _text(self.schema)
        if type(self.shape) is not tuple:
            raise TypeError("expected immutable field shape")
        for dimension in self.shape:
            _nonnegative(dimension)
        if type(self.source_layer) is not str or self.source_layer not in ("agent_observation", "belief", "world_truth", "diagnostics"):
            raise ValueError("unsupported declared observation source layer")
        for value in (self.unit, self.frame):
            if value is not None and type(value) is not str:
                raise TypeError("optional field semantics must be text")


@dataclass(frozen=True)
class ObservationContractDescription:
    """Existing declared observation contract, distinct from the owner read path."""

    view_ref: str
    major: int
    minor: int
    required: tuple[ObservationFieldDescription, ...]
    optional: tuple[ObservationFieldDescription, ...]
    requires_owner_input: bool
    admitted_view_ref: str | None
    admitted_view_schema_version: str | None

    def __post_init__(self) -> None:
        _text(self.view_ref)
        _nonnegative(self.major)
        _nonnegative(self.minor)
        if type(self.requires_owner_input) is not bool:
            raise TypeError("expected owner-input requirement")
        if type(self.required) is not tuple or type(self.optional) is not tuple:
            raise TypeError("expected immutable declared fields")
        fields = self.required + self.optional
        if any(type(item) is not ObservationFieldDescription for item in fields):
            raise TypeError("expected declared observation field descriptions")
        if len({item.name for item in fields}) != len(fields):
            raise ValueError("duplicate declared observation fields")
        if (self.admitted_view_ref is None) != (self.admitted_view_schema_version is None):
            raise ValueError("admitted observation view identity and version must be paired")
        if self.admitted_view_ref is not None:
            _text(self.admitted_view_ref)
            _text(self.admitted_view_schema_version)
            if self.admitted_view_ref != self.view_ref:
                raise ValueError("admitted view does not match declared view")
        if self.requires_owner_input and self.admitted_view_ref is None:
            raise ValueError("required owner-input view must be admitted")


@dataclass(frozen=True)
class ActionContractDescription:
    """Declared interface, not admission of a particular decision or effect."""

    interface_ref: str
    major: int
    minor: int
    dimension: int
    authority_scope: str
    timing: str

    def __post_init__(self) -> None:
        _text(self.interface_ref)
        _text(self.authority_scope)
        for value in (self.major, self.minor, self.dimension):
            _nonnegative(value)
        if type(self.timing) is not str or self.timing not in ("window", "per_tick", "per_second"):
            raise ValueError("unsupported declared action timing")


class AgencyMemberAdmissionState(str, Enum):
    CURRENT_ADMITTED = "current_admitted"


@dataclass(frozen=True)
class AgencyMemberAdmissionEvidence:
    """Point-in-time selected owner-validated admission and live member status.

    Declared scope/interface/cadence facts are not transferable authorization,
    action validation, current visibility, command execution, or evidence of
    an action producer. Constructing this detached value proves no admission.
    """

    source: AgencyMemberSource
    policy_id: str
    policy_version: str
    role_id: str
    domain: str
    admission_schema_version: str
    checkpoint_ref: str
    checkpoint_owner_ref: str
    stateful: bool
    scheduler_status: str
    scheduler_decision_period_s: float
    observation: ObservationContractDescription
    action: ActionContractDescription

    def __post_init__(self) -> None:
        if type(self.source) is not AgencyMemberSource:
            raise TypeError("expected exact selected Agency member source")
        for value in (self.policy_id, self.policy_version, self.role_id, self.domain, self.admission_schema_version,
                      self.checkpoint_ref, self.checkpoint_owner_ref):
            _text(value)
        if type(self.stateful) is not bool or type(self.scheduler_status) is not str or self.scheduler_status != "running":
            raise ValueError("expected active, currently admitted scheduler status")
        try:
            valid_period = (
                type(self.scheduler_decision_period_s) in (int, float)
                and isfinite(self.scheduler_decision_period_s)
                and self.scheduler_decision_period_s >= 0
            )
        except OverflowError:
            valid_period = False
        if not valid_period:
            raise ValueError("expected finite scheduler period")
        if type(self.observation) is not ObservationContractDescription or type(self.action) is not ActionContractDescription:
            raise TypeError("expected exact declared Policy interfaces")

    @property
    def admission_state(self) -> AgencyMemberAdmissionState:
        return AgencyMemberAdmissionState.CURRENT_ADMITTED
