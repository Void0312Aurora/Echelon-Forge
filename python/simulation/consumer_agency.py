"""Trusted scoped read access to actual neutral member/Policy admission facts."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID, uuid4

from echelon_forge_sdk.contracts.consumer_agency import (
    AGENCY_MEMBER_ADMISSION_SERVICE,
    AgencyMemberAdmissionEvidence,
)
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason, LocalOwnerServiceSelection
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost
from python.simulation.neutral_record_transfer import (
    NeutralRecordEndpoint,
    NeutralRecordTransferError,
    SelectedNeutralRecordMember,
)


class _NeutralMemberAdmissionReader:
    """One local scoped reader; no member handles, mutation or new admission."""

    def __init__(
        self, member: SelectedNeutralRecordMember, scope: LocalOwnerServiceSelection,
        release: Callable[[_NeutralMemberAdmissionReader], None],
    ) -> None:
        self._member: SelectedNeutralRecordMember | None = member
        self._scope = scope
        self._release = release

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return AGENCY_MEMBER_ADMISSION_SERVICE.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return AGENCY_MEMBER_ADMISSION_SERVICE.contract_ref

    @property
    def contract_version(self) -> str:
        return AGENCY_MEMBER_ADMISSION_SERVICE.contract_version

    @property
    def closed(self) -> bool:
        return self._member is None

    def read(self) -> AgencyMemberAdmissionEvidence:
        if self._member is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        try:
            return self._member.describe_admission(self._scope)
        except NeutralRecordTransferError as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error

    def close(self) -> None:
        if self._member is not None:
            self._member = None
            self._release(self)


def create_neutral_agency_admission_host(
    endpoints: tuple[NeutralRecordEndpoint, ...], *, max_active_sessions: int,
) -> EmbeddedReadHost[AgencyMemberAdmissionEvidence]:
    """Assemble a bounded exact neutral Agency view, with independent member scopes.

    Trusted caller supplies actual current member endpoints with independently
    selected resource pins and record expectations. The scope labels are
    local Host routes, not a roster discovery or grant. All Owner and Host
    access remains caller-serialized. The bound is for this Host's live
    readers; closing one never retires an independently selected member.
    """
    if type(endpoints) is not tuple or not 1 <= len(endpoints) <= 64:
        raise ValueError("expected a finite explicit set of selected neutral members")
    if type(max_active_sessions) is not int or not 1 <= max_active_sessions <= 1024:
        raise ValueError("expected positive bounded concurrent local session count")
    try:
        members = tuple(SelectedNeutralRecordMember(endpoint) for endpoint in endpoints)
    except NeutralRecordTransferError as error:
        raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
    if len({member.generation for member in members}) != len(members):
        raise ValueError("duplicate selected neutral member generation")

    active: set[_NeutralMemberAdmissionReader] = set()
    scopes: dict[UUID, LocalOwnerServiceSelection] = {}

    def open_reader(scope_id: UUID, member: SelectedNeutralRecordMember) -> _NeutralMemberAdmissionReader:
        if len(active) >= max_active_sessions:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, "agency.member_session_capacity_reached")
        reader = _NeutralMemberAdmissionReader(member, scopes[scope_id], active.discard)
        active.add(reader)
        # The existing EmbeddedReadHost validates a live provider read at
        # attach and closes it on failure, returning this capacity slot.
        return reader

    bindings = tuple(
        EmbeddedReadBinding(
            AGENCY_MEMBER_ADMISSION_SERVICE,
            lambda scope_id=scope_id, member=member: open_reader(scope_id, member),
            owner_scope_id=scope_id,
        )
        for scope_id, member in zip((uuid4() for _ in members), members)
    )
    host = EmbeddedReadHost(bindings=bindings)
    scopes.update((route.scope.owner_scope_id, route) for route in host.available_scoped_selections())
    return host
