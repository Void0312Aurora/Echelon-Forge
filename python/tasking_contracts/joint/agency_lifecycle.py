"""Joint-owner identity, assignment, host and succession lifecycle.

This is an owner-specific Agency slice for the maintained scripted Joint
consumer. Explicit bounded command delegation retains the exact target/scope
and rechecks every parent. It deliberately does not register a repository-wide
identity service, solve command conflicts, or infer permissions from graph labels.
The Joint runtime asks this owner at command issue, delivery and inbox
consumption boundaries; transport reachability and final domain/native effects
remain separate owners.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from typing import Any, Mapping, Protocol
from weakref import ref

from python.composition.values import freeze_json_mapping
from ..common.command_link import _payload_is_immutable


INFORMATION_CLASSIFICATION_RANK = {
    "public": 0,
    "restricted": 1,
    "command": 2,
    "sensitive": 3,
}


def _text(value: Any, field_name: str) -> str:
    if type(value) is not str:
        raise TypeError(f"joint agency {field_name} must be a string")
    result = value.strip()
    if not result:
        raise ValueError(f"joint agency {field_name} must be non-empty")
    return result


def _clock(value: Any, field_name: str = "clock_s") -> float:
    if type(value) not in (float, int):
        raise ValueError(f"joint agency {field_name} must be finite and non-negative")
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValueError(f"joint agency {field_name} must be finite and non-negative") from exc
    if not isfinite(result) or result < 0.0:
        raise ValueError(f"joint agency {field_name} must be finite and non-negative")
    return result


@dataclass(frozen=True, slots=True)
class JointSubjectRef:
    owner_scope: str
    subject_id: str
    incarnation: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "owner_scope", _text(self.owner_scope, "owner_scope"))
        object.__setattr__(self, "subject_id", _text(self.subject_id, "subject_id"))
        object.__setattr__(self, "incarnation", _text(self.incarnation, "incarnation"))


@dataclass(frozen=True, slots=True)
class JointPositionRef:
    owner_scope: str
    position_id: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "owner_scope", _text(self.owner_scope, "owner_scope"))
        object.__setattr__(self, "position_id", _text(self.position_id, "position_id"))


@dataclass(frozen=True, slots=True)
class JointHostRef:
    owner_scope: str
    host_id: str
    incarnation: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "owner_scope", _text(self.owner_scope, "owner_scope"))
        object.__setattr__(self, "host_id", _text(self.host_id, "host_id"))
        object.__setattr__(self, "incarnation", _text(self.incarnation, "incarnation"))


@dataclass(frozen=True, slots=True)
class JointEndpointRef:
    owner_scope: str
    endpoint_id: str
    incarnation: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "owner_scope", _text(self.owner_scope, "owner_scope"))
        object.__setattr__(self, "endpoint_id", _text(self.endpoint_id, "endpoint_id"))
        object.__setattr__(self, "incarnation", _text(self.incarnation, "incarnation"))


@dataclass(frozen=True, slots=True)
class JointInformationSourceRef:
    owner_scope: str
    source_id: str
    revision: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "owner_scope", _text(self.owner_scope, "owner_scope"))
        object.__setattr__(self, "source_id", _text(self.source_id, "source_id"))
        object.__setattr__(self, "revision", _text(self.revision, "revision"))


@dataclass(frozen=True, slots=True)
class JointAssignment:
    position: JointPositionRef
    subject: JointSubjectRef
    host: JointHostRef
    endpoint: JointEndpointRef
    information_source: JointInformationSourceRef
    revision: int
    active: bool = True

    def __post_init__(self) -> None:
        if (type(self.position) is not JointPositionRef or type(self.subject) is not JointSubjectRef
                or type(self.host) is not JointHostRef or type(self.endpoint) is not JointEndpointRef
                or type(self.information_source) is not JointInformationSourceRef):
            raise TypeError("joint agency assignment reference kind mismatch")
        if type(self.revision) is not int or self.revision <= 0:
            raise ValueError("joint agency assignment revision must be a positive integer")
        scopes = {
            self.position.owner_scope,
            self.subject.owner_scope,
            self.host.owner_scope,
            self.endpoint.owner_scope,
            self.information_source.owner_scope,
        }
        if len(scopes) != 1:
            raise ValueError("joint agency assignment references must share owner scope")
        if type(self.active) is not bool:
            raise TypeError("joint agency assignment active must be bool")


@dataclass(frozen=True, slots=True)
class JointCommandGrant:
    grant_id: str
    grantor: JointSubjectRef
    source_position: JointPositionRef
    target_position: JointPositionRef
    scope: str
    issued_at_s: float
    valid_until_s: float | None
    position_revision: int
    source_assignment_revision: int
    target_assignment_revision: int
    delegation_depth: int = 0
    parent_grant: JointCommandGrant | None = None

    def __post_init__(self) -> None:
        if (type(self.grantor) is not JointSubjectRef or type(self.source_position) is not JointPositionRef
                or type(self.target_position) is not JointPositionRef):
            raise TypeError("joint agency command grant reference kind mismatch")
        object.__setattr__(self, "grant_id", _text(self.grant_id, "grant_id"))
        object.__setattr__(self, "scope", _text(self.scope, "scope"))
        issued = _clock(self.issued_at_s, "issued_at_s")
        object.__setattr__(self, "issued_at_s", issued)
        if self.valid_until_s is not None:
            expiry = _clock(self.valid_until_s, "valid_until_s")
            if expiry < issued:
                raise ValueError("joint agency grant expiry precedes issue time")
            object.__setattr__(self, "valid_until_s", expiry)
        if type(self.position_revision) is not int or self.position_revision <= 0:
            raise ValueError("joint agency grant position revision must be positive")
        for field_name in ("source_assignment_revision", "target_assignment_revision"):
            value = getattr(self, field_name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"joint agency grant {field_name} must be positive")
        if self.grantor.owner_scope != self.source_position.owner_scope:
            raise ValueError("joint agency grantor must share source owner scope")
        if self.source_position.owner_scope != self.target_position.owner_scope:
            raise ValueError("joint agency grant positions must share owner scope")
        if type(self.delegation_depth) is not int or self.delegation_depth < 0:
            raise ValueError("joint agency command delegation depth must be a non-negative integer")
        if self.parent_grant is not None:
            parent = self.parent_grant
            if type(parent) is not JointCommandGrant:
                raise TypeError("joint agency command parent must be an exact command grant")
            if (parent.target_position != self.target_position or parent.scope != self.scope
                    or self.delegation_depth >= parent.delegation_depth
                    or self.issued_at_s < parent.issued_at_s
                    or (parent.valid_until_s is not None and (
                        self.valid_until_s is None or self.valid_until_s > parent.valid_until_s
                    ))):
                raise ValueError("joint agency delegated command exceeds parent authority")


@dataclass(frozen=True, slots=True)
class JointSuccessionGrant:
    grant_id: str
    grantor: JointSubjectRef
    grantor_position: JointPositionRef = field(kw_only=True)
    position: JointPositionRef
    successor: JointSubjectRef
    issued_at_s: float
    valid_until_s: float | None
    position_revision: int
    reason: str

    def __post_init__(self) -> None:
        if (type(self.grantor) is not JointSubjectRef or type(self.grantor_position) is not JointPositionRef
                or type(self.position) is not JointPositionRef
                or type(self.successor) is not JointSubjectRef):
            raise TypeError("joint agency succession grant reference kind mismatch")
        object.__setattr__(self, "grant_id", _text(self.grant_id, "grant_id"))
        object.__setattr__(self, "reason", _text(self.reason, "reason"))
        issued = _clock(self.issued_at_s, "issued_at_s")
        object.__setattr__(self, "issued_at_s", issued)
        if self.valid_until_s is not None:
            expiry = _clock(self.valid_until_s, "valid_until_s")
            if expiry < issued:
                raise ValueError("joint agency succession expiry precedes issue time")
            object.__setattr__(self, "valid_until_s", expiry)
        if type(self.position_revision) is not int or self.position_revision <= 0:
            raise ValueError("joint agency succession position revision must be positive")
        scopes = {self.grantor.owner_scope, self.grantor_position.owner_scope,
                  self.position.owner_scope, self.successor.owner_scope}
        if len(scopes) != 1:
            raise ValueError("joint agency succession references must share owner scope")


@dataclass(frozen=True, slots=True, eq=False)
class _ReportFields(Mapping[str, Any]):
    """Expose the validated report as a mapping with a visible tuple closure.

    CommandLink can inspect frozen dataclass fields, but cannot infer that a
    mapping proxy has no mutable backing alias. Preserve mapping equality and
    insertion order without weakening that generic transport rule.
    """

    _entries: tuple[tuple[str, Any], ...]

    def __getitem__(self, key):
        for name, value in self._entries:
            if key == name:
                return value
        raise KeyError(key)

    def __iter__(self):
        return (name for name, _ in self._entries)

    def __len__(self):
        return len(self._entries)


def _report_fields(value):
    if isinstance(value, Mapping):
        return _ReportFields(tuple((k, _report_fields(v)) for k, v in value.items()))
    if type(value) is tuple:
        return tuple(_report_fields(v) for v in value)
    return value


class _WeakInformationReference:
    # Python 3.10 has no dataclass weakref_slot. A publisher must not keep a
    # history of every report alive merely to recognize outstanding messages.
    __slots__ = ("__weakref__",)


@dataclass(frozen=True, slots=True)
class JointInformationReport(_WeakInformationReference):
    """Immutable source-owned report; provenance does not establish truth."""

    report_id: str
    source: JointInformationSourceRef
    source_assignment_revision: int
    observation_clock_s: float
    published_clock_s: float
    classification: str
    confidence: float
    payload: Mapping[str, Any]
    provenance: tuple[str, ...] = ()
    valid_until_s: float | None = None
    # An assignment revision is local to its position. Different positions
    # can deliberately share the same information source and revision.
    source_position: JointPositionRef = field(kw_only=True)

    def __post_init__(self) -> None:
        if type(self.source) is not JointInformationSourceRef:
            raise TypeError("joint agency report source kind mismatch")
        if type(self.source_position) is not JointPositionRef:
            raise TypeError("joint agency report source position kind mismatch")
        if self.source_position.owner_scope != self.source.owner_scope:
            raise ValueError("joint agency report source position scope mismatch")
        object.__setattr__(self, "report_id", _text(self.report_id, "report_id"))
        classification = _text(self.classification, "classification").lower()
        if classification not in INFORMATION_CLASSIFICATION_RANK:
            raise ValueError("joint agency report classification is unsupported")
        object.__setattr__(self, "classification", classification)
        if type(self.source_assignment_revision) is not int or self.source_assignment_revision <= 0:
            raise ValueError("joint agency report source assignment revision must be positive")
        observed = _clock(self.observation_clock_s, "observation_clock_s")
        published = _clock(self.published_clock_s, "published_clock_s")
        if published < observed:
            raise ValueError("joint agency report publication precedes observation")
        object.__setattr__(self, "observation_clock_s", observed)
        object.__setattr__(self, "published_clock_s", published)
        if type(self.confidence) not in (int, float) or not 0.0 <= self.confidence <= 1.0:
            raise ValueError("joint agency report confidence must be in [0, 1]")
        object.__setattr__(self, "confidence", float(self.confidence))
        object.__setattr__(self, "payload", _report_fields(freeze_json_mapping(self.payload)))
        object.__setattr__(self, "provenance", tuple(_text(item, "provenance") for item in self.provenance))
        if self.valid_until_s is not None:
            valid_until = _clock(self.valid_until_s, "valid_until_s")
            if valid_until < published:
                raise ValueError("joint agency report expiry precedes publication")
            object.__setattr__(self, "valid_until_s", valid_until)


@dataclass(frozen=True, slots=True)
class JointInformationView:
    """Role-specific output names in one versioned view, not raw payload keys.

    The domain adapter owns the catalogue and derived values. This description
    alone grants no access; a live distribution grant must authorize it.
    """

    role_id: str
    view_id: str
    schema_version: str
    fields: tuple[str, ...]

    def __post_init__(self) -> None:
        for name in ("role_id", "view_id", "schema_version"):
            object.__setattr__(self, name, _text(getattr(self, name), name))
        if type(self.fields) is not tuple or not self.fields:
            raise ValueError("joint agency information view requires a non-empty field tuple")
        if any(type(name) is not str or not name or name != name.strip() for name in self.fields):
            raise ValueError("joint agency information view requires exact field names")
        if len(set(self.fields)) != len(self.fields):
            raise ValueError("joint agency information view has duplicate fields")


@dataclass(frozen=True, slots=True)
class JointInformationGrant:
    """Explicit distribution right, independent of transport reachability."""

    grant_id: str
    grantor: JointSubjectRef
    grantor_position: JointPositionRef = field(kw_only=True)
    source_position: JointPositionRef
    source: JointInformationSourceRef
    source_assignment_revision: int
    recipient_position: JointPositionRef
    recipient_assignment_revision: int
    classification_ceiling: str
    scope: str
    issued_at_s: float
    valid_until_s: float | None
    # None retains the host's whole-report path, never a wildcard Policy view.
    view: JointInformationView | None = field(default=None, kw_only=True)
    max_observation_age_s: float | None = field(default=None, kw_only=True)
    minimum_confidence: float = field(default=0.0, kw_only=True)
    requires_delivery: bool = field(default=False, kw_only=True)

    def __post_init__(self) -> None:
        if type(self.requires_delivery) is not bool:
            raise TypeError("joint agency information delivery requirement must be boolean")
        if self.max_observation_age_s is not None:
            object.__setattr__(self, "max_observation_age_s", _clock(self.max_observation_age_s, "max_observation_age_s"))
        if type(self.minimum_confidence) not in (int, float) or not 0 <= self.minimum_confidence <= 1:
            raise ValueError("joint agency minimum_confidence must be in [0, 1]")
        object.__setattr__(self, "minimum_confidence", float(self.minimum_confidence))
        if self.view is not None and type(self.view) is not JointInformationView:
            raise TypeError("joint agency information grant view kind mismatch")
        if (type(self.grantor) is not JointSubjectRef or type(self.grantor_position) is not JointPositionRef
                or type(self.source_position) is not JointPositionRef
                or type(self.source) is not JointInformationSourceRef
                or type(self.recipient_position) is not JointPositionRef):
            raise TypeError("joint agency information grant reference kind mismatch")
        object.__setattr__(self, "grant_id", _text(self.grant_id, "grant_id"))
        object.__setattr__(self, "scope", _text(self.scope, "scope"))
        ceiling = _text(self.classification_ceiling, "classification_ceiling").lower()
        if ceiling not in INFORMATION_CLASSIFICATION_RANK:
            raise ValueError("joint agency information grant classification is unsupported")
        object.__setattr__(self, "classification_ceiling", ceiling)
        for field_name in ("source_assignment_revision", "recipient_assignment_revision"):
            value = getattr(self, field_name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"joint agency information grant {field_name} must be positive")
        issued = _clock(self.issued_at_s, "issued_at_s")
        object.__setattr__(self, "issued_at_s", issued)
        if self.valid_until_s is not None:
            expiry = _clock(self.valid_until_s, "valid_until_s")
            if expiry < issued:
                raise ValueError("joint agency information grant expiry precedes issue time")
            object.__setattr__(self, "valid_until_s", expiry)
        scopes = {
            self.grantor.owner_scope,
            self.grantor_position.owner_scope,
            self.source_position.owner_scope,
            self.source.owner_scope,
            self.recipient_position.owner_scope,
        }
        if len(scopes) != 1:
            raise ValueError("joint agency information grant references must share owner scope")


@dataclass(frozen=True, slots=True)
class JointInformationAdmission(_WeakInformationReference):
    """Consumer admission after delivery; it is not a delivery receipt."""

    report: JointInformationReport
    grant_id: str
    recipient_position: JointPositionRef
    admitted_clock_s: float

    def __post_init__(self) -> None:
        if type(self.report) is not JointInformationReport or type(self.recipient_position) is not JointPositionRef:
            raise TypeError("joint agency information admission reference kind mismatch")
        if self.report.source_position.owner_scope != self.recipient_position.owner_scope:
            raise ValueError("joint agency information admission owner scope mismatch")
        object.__setattr__(self, "grant_id", _text(self.grant_id, "grant_id"))
        object.__setattr__(self, "admitted_clock_s", _clock(self.admitted_clock_s, "admitted_clock_s"))


class JointInformationDeliveryOwner(Protocol):
    """Live transport receiver, not a source label or an authority grant."""

    def confirms_information_delivery(
        self, admission: JointInformationAdmission, *, agency: JointAgencyOwner, scope: str, clock_s: float,
    ) -> bool: ...


@dataclass(frozen=True, slots=True)
class _InformationSelection:
    grant: JointInformationGrant
    # Never retain a live runtime in a grant, snapshot or continuation.
    delivery: ref[JointInformationDeliveryOwner] | None

    def owner(self) -> JointInformationDeliveryOwner | None:
        if self.delivery is None:
            return None
        owner = self.delivery()
        if owner is None:
            raise ValueError("joint agency information delivery owner unavailable")
        return owner


@dataclass(frozen=True, slots=True)
class JointPositionSnapshot:
    position: JointPositionRef
    node_id: str
    position_revision: int
    assignment: JointAssignment | None
    endpoint_available: bool
    last_assignment_revision: int


@dataclass(frozen=True, slots=True)
class JointAgencyAudit:
    operation: str
    position: JointPositionRef
    clock_s: float
    position_revision: int
    assignment_revision: int | None
    reason: str
    subject: JointSubjectRef | None
    # Historical labels, never the live grant object.
    grant_id: str | None = field(default=None, kw_only=True)
    grantor: JointSubjectRef | None = field(default=None, kw_only=True)
    grantor_position: JointPositionRef | None = field(default=None, kw_only=True)


@dataclass(frozen=True, slots=True)
class _AgencyState:
    owner_scope: str
    positions: tuple[JointPositionSnapshot, ...]
    eligible_successors: tuple[tuple[JointPositionRef, tuple[JointSubjectRef, ...]], ...]
    audit: tuple[JointAgencyAudit, ...]


_CHECKPOINT_ISSUER = object()


class JointAgencyCheckpoint:
    """Opaque local organization history, never live or restorable grants.

    Assignment/position facts, successor eligibility and audit values can be
    reconstructed in an independent owner. Command, information and succession
    rights must be issued independently by that receiver's current owner.
    """

    __slots__ = ("_issuer", "_state", "_source_owner")

    def __init__(self):
        raise TypeError("joint agency checkpoint must be owner issued")

    @classmethod
    def _issue(cls, state, source):
        result = object.__new__(cls)
        object.__setattr__(result, "_issuer", _CHECKPOINT_ISSUER)
        object.__setattr__(result, "_state", state)
        object.__setattr__(result, "_source_owner", ref(source))
        return result

    def __setattr__(self, name, value):
        raise AttributeError("joint agency checkpoint is immutable")

    def __copy__(self):
        raise TypeError("joint agency checkpoint is process local")

    def __deepcopy__(self, memo):
        raise TypeError("joint agency checkpoint is process local")

    def __reduce_ex__(self, protocol):
        raise TypeError("joint agency checkpoint is process local")


@dataclass
class _PositionState:
    position: JointPositionRef
    node_id: str
    position_revision: int
    assignment: JointAssignment | None
    endpoint_available: bool
    last_assignment_revision: int


class JointAgencyOwner:
    """The maintained Joint owner for independent position/assignment state."""

    def __init__(self, owner_scope: str):
        self.owner_scope = _text(owner_scope, "owner_scope")
        self._positions: dict[str, _PositionState] = {}
        self._node_to_position: dict[str, str] = {}
        self._eligible_successors: dict[str, set[JointSubjectRef]] = {}
        self._active_command_grants: dict[str, JointCommandGrant] = {}
        self._active_information_grants: dict[str, _InformationSelection] = {}
        self._active_succession_grants: dict[str, JointSuccessionGrant] = {}
        self._audit: list[JointAgencyAudit] = []
        self._closed = False

    def __reduce_ex__(self, protocol: int):
        # Python's default copy/deepcopy and pickle protocols would otherwise
        # share the incumbent tables or duplicate live rights. Only detached
        # organization history may initialize a different owner.
        raise TypeError("joint agency live owner is not transferable; use capture_continuation")

    @property
    def audit(self) -> tuple[JointAgencyAudit, ...]:
        return tuple(self._audit)

    def _require_open(self) -> None:
        if self._closed:
            raise RuntimeError("joint agency owner is closed")

    def register_position(
        self,
        *,
        position: JointPositionRef,
        node_id: str,
        assignment: JointAssignment | None,
        endpoint_available: bool = True,
    ) -> None:
        self._require_open()
        if type(position) is not JointPositionRef or position.owner_scope != self.owner_scope:
            raise ValueError("joint agency position owner scope mismatch")
        node = _text(node_id, "node_id")
        if position.position_id in self._positions or node in self._node_to_position:
            raise ValueError("joint agency position or node already registered")
        if assignment is not None:
            if type(assignment) is not JointAssignment:
                raise TypeError("joint agency initial assignment kind mismatch")
            if assignment.position != position or assignment.position.owner_scope != self.owner_scope:
                raise ValueError("joint agency initial assignment mismatch")
        if type(endpoint_available) is not bool:
            raise TypeError("joint agency endpoint availability must be bool")
        self._positions[position.position_id] = _PositionState(
            position, node, 1, assignment, endpoint_available,
            0 if assignment is None else assignment.revision,
        )
        self._node_to_position[node] = position.position_id

    def allow_successor(self, position: JointPositionRef, subject: JointSubjectRef) -> None:
        self._require_open()
        self._require_position(position)
        if type(subject) is not JointSubjectRef:
            raise TypeError("joint agency successor subject kind mismatch")
        self._require_scope(subject.owner_scope)
        self._eligible_successors.setdefault(position.position_id, set()).add(subject)

    def snapshot(self, position: JointPositionRef) -> JointPositionSnapshot:
        state = self._require_position(position)
        return JointPositionSnapshot(
            state.position, state.node_id, state.position_revision,
            state.assignment, state.endpoint_available, state.last_assignment_revision,
        )

    def assignment_for_node(self, node_id: str) -> JointAssignment | None:
        self._require_open()
        position_id = self._node_to_position.get(_text(node_id, "node_id"))
        if position_id is None:
            raise KeyError("joint agency node is not registered")
        return self._positions[position_id].assignment

    def capture_continuation(self) -> JointAgencyCheckpoint:
        """Capture historical organization values, excluding every live grant."""

        return JointAgencyCheckpoint._issue(self._continuation_state(), self)

    def _continuation_state(self) -> _AgencyState:
        self._require_open()
        if type(self) is not JointAgencyOwner or set(vars(self)) != {
            "owner_scope", "_positions", "_node_to_position", "_eligible_successors",
            "_active_command_grants", "_active_information_grants", "_active_succession_grants",
            "_audit", "_closed",
        }:
            raise TypeError("joint agency continuation owner closure is unsupported")
        if self._node_to_position != {
            state.node_id: position_id for position_id, state in self._positions.items()
        }:
            raise ValueError("joint agency continuation node mapping mismatch")
        for position_id, item in self._positions.items():
            if (
                type(item) is not _PositionState
                or set(vars(item)) != {
                    "position", "node_id", "position_revision", "assignment", "endpoint_available",
                    "last_assignment_revision",
                }
                or item.position.position_id != position_id
                or item.position.owner_scope != self.owner_scope
                or type(item.position_revision) is not int or item.position_revision <= 0
                or type(item.endpoint_available) is not bool
                or type(item.last_assignment_revision) is not int or item.last_assignment_revision < 0
                or (item.assignment is not None and (
                    type(item.assignment) is not JointAssignment
                    or item.assignment.position != item.position
                    or item.assignment.revision != item.last_assignment_revision
                ))
            ):
                raise TypeError("joint agency continuation position closure is unsupported")
        positions = tuple(
            self.snapshot(state.position)
            for state in sorted(self._positions.values(), key=lambda item: item.position.position_id)
        )
        successors = tuple(
            (
                self._positions[position_id].position,
                tuple(sorted(subjects, key=lambda subject: (subject.subject_id, subject.incarnation))),
            )
            for position_id, subjects in sorted(self._eligible_successors.items())
        )
        state = _AgencyState(
            owner_scope=self.owner_scope,
            positions=positions,
            eligible_successors=successors,
            audit=tuple(self._audit),
        )
        if not _payload_is_immutable(state):
            raise TypeError("joint agency continuation values are unsupported")
        return state

    @staticmethod
    def _checkpoint_state(checkpoint: JointAgencyCheckpoint) -> _AgencyState:
        if (
            type(checkpoint) is not JointAgencyCheckpoint
            or getattr(checkpoint, "_issuer", None) is not _CHECKPOINT_ISSUER
            or type(getattr(checkpoint, "_state", None)) is not _AgencyState
        ):
            raise TypeError("joint agency continuation checkpoint kind is unsupported")
        return checkpoint._state

    def require_continuation_compatible(self, checkpoint: JointAgencyCheckpoint) -> None:
        """Check an independently selected receiver; do not install any rights."""
        state = self._checkpoint_state(checkpoint)
        current = self._continuation_state()
        source = checkpoint._source_owner()
        if source is self:
            raise ValueError("joint agency continuation requires an independent receiver")
        if source is not None and (
            any(getattr(self, name) is getattr(source, name) for name in (
                "_positions", "_node_to_position", "_eligible_successors", "_active_command_grants",
                "_active_information_grants", "_active_succession_grants", "_audit",
            ))
            or any(item is previous for item in self._positions.values()
                   for previous in source._positions.values())
            or any(subjects is previous for subjects in self._eligible_successors.values()
                   for previous in source._eligible_successors.values())
        ):
            raise ValueError("joint agency continuation receiver shares source state")
        if (
            current.owner_scope != state.owner_scope
            or current.positions != state.positions
            or current.eligible_successors != state.eligible_successors
        ):
            raise ValueError("joint agency continuation receiver organization mismatch")

    @classmethod
    def restore_continuation(cls, checkpoint: JointAgencyCheckpoint) -> "JointAgencyOwner":
        """Reconstruct organization history only, with NO active grants.

        An explicit receiver must issue its own current command/information/
        succession rights before using the reconstructed owner in a runtime.
        """
        if cls is not JointAgencyOwner:
            raise TypeError("joint agency continuation owner implementation is unsupported")
        state = cls._checkpoint_state(checkpoint)
        owner = cls(state.owner_scope)
        for position in state.positions:
            owner.register_position(
                position=position.position,
                node_id=position.node_id,
                assignment=position.assignment,
                endpoint_available=position.endpoint_available,
            )
            owner._positions[position.position.position_id].position_revision = position.position_revision
            owner._positions[position.position.position_id].last_assignment_revision = position.last_assignment_revision
        for position, subjects in state.eligible_successors:
            for subject in subjects:
                owner.allow_successor(position, subject)

        owner._audit = list(state.audit)
        owner.require_continuation_compatible(checkpoint)
        return owner

    def rehost(
        self,
        position: JointPositionRef,
        *,
        expected_assignment_revision: int,
        host: JointHostRef,
        endpoint: JointEndpointRef,
        information_source: JointInformationSourceRef | None = None,
        clock_s: float,
    ) -> JointAssignment:
        state = self._require_position(position)
        assignment = self._require_current_assignment(state, expected_assignment_revision)
        now = _clock(clock_s)
        # JointAssignment checks the kinds and scope of the entire selection
        # before the first change to the incumbent or its history.
        source = assignment.information_source if information_source is None else information_source
        updated = JointAssignment(
            position, assignment.subject, host, endpoint, source, assignment.revision + 1, True,
        )
        state.assignment = updated
        state.last_assignment_revision = updated.revision
        state.endpoint_available = True
        self._audit.append(JointAgencyAudit(
            "rehost", position, now, state.position_revision,
            updated.revision, "host and endpoint changed", updated.subject,
        ))
        return updated

    def set_endpoint_available(self, position: JointPositionRef, *, available: bool, clock_s: float) -> None:
        state = self._require_position(position)
        if type(available) is not bool:
            raise TypeError("joint agency endpoint availability must be bool")
        now = _clock(clock_s)
        state.endpoint_available = available
        self._audit.append(JointAgencyAudit(
            "endpoint_availability", position, now, state.position_revision,
            None if state.assignment is None else state.assignment.revision,
            "available" if available else "unavailable",
            None if state.assignment is None else state.assignment.subject,
        ))

    def retire_incumbent(
        self,
        position: JointPositionRef,
        *,
        expected_assignment_revision: int,
        clock_s: float,
        reason: str,
    ) -> None:
        state = self._require_position(position)
        assignment = self._require_current_assignment(state, expected_assignment_revision)
        now = _clock(clock_s)
        explanation = _text(reason, "reason")
        state.assignment = None
        state.position_revision += 1
        state.endpoint_available = False
        self._revoke_position_grants(position)
        self._audit.append(JointAgencyAudit(
            "retire_incumbent", position, now, state.position_revision,
            assignment.revision, explanation, assignment.subject,
        ))

    def issue_succession_grant(
        self,
        position: JointPositionRef,
        *,
        grant_id: str,
        grantor: JointSubjectRef,
        successor: JointSubjectRef,
        clock_s: float,
        valid_until_s: float | None,
        reason: str,
        grantor_position: JointPositionRef | None = None,
    ) -> JointSuccessionGrant:
        state = self._require_position(position)
        if state.assignment is not None:
            raise RuntimeError("joint agency succession requires vacant position")
        if type(successor) is not JointSubjectRef:
            raise TypeError("joint agency successor subject kind mismatch")
        self._require_scope(successor.owner_scope)
        if successor not in self._eligible_successors.get(position.position_id, set()):
            raise ValueError("joint agency successor is not eligible for position")
        issuer = self._resolve_grantor_position(grantor, grantor_position)
        grant = JointSuccessionGrant(
            grant_id, grantor, position, successor, clock_s, valid_until_s,
            state.position_revision, reason, grantor_position=issuer,
        )
        if grant.grant_id in self._active_succession_grants:
            raise ValueError("joint agency succession grant already active")
        self._active_succession_grants[grant.grant_id] = grant
        self._audit.append(JointAgencyAudit(
            "issue_succession_grant", position, grant.issued_at_s, state.position_revision,
            None, grant.reason, successor, grant_id=grant.grant_id, grantor=grant.grantor,
            grantor_position=grant.grantor_position,
        ))
        return grant

    def _require_succession_grant(self, grant: JointSuccessionGrant) -> _PositionState:
        self._require_open()
        if type(grant) is not JointSuccessionGrant:
            raise TypeError("joint agency succession grant kind mismatch")
        # Compare the live selection before even expiring a grant: a stale
        # caller must not consume an equal reissue or another receiver's grant.
        if self._active_succession_grants.get(grant.grant_id) is not grant:
            raise ValueError("joint agency succession grant is stale or revoked")
        state = self._require_position(grant.position)
        if grant.position_revision != state.position_revision:
            raise ValueError("joint agency succession grant is stale or revoked")
        return state

    def revoke_succession_grant(self, grant: JointSuccessionGrant, *, clock_s: float, reason: str) -> None:
        """Withdraw one pending selection without changing vacancy or eligibility."""
        state = self._require_succession_grant(grant)
        now, explanation = _clock(clock_s), _text(reason, "reason")
        if now < grant.issued_at_s:
            raise ValueError("joint agency succession revocation precedes issue time")
        self._active_succession_grants.pop(grant.grant_id)
        self._audit.append(JointAgencyAudit(
            "revoke_succession_grant", state.position, now, state.position_revision,
            None, explanation, grant.successor, grant_id=grant.grant_id, grantor=grant.grantor,
            grantor_position=grant.grantor_position,
        ))

    def accept_succession(
        self,
        grant: JointSuccessionGrant,
        *,
        host: JointHostRef,
        endpoint: JointEndpointRef,
        information_source: JointInformationSourceRef,
        clock_s: float,
    ) -> JointAssignment:
        state = self._require_succession_grant(grant)
        now = _clock(clock_s)
        if now < grant.issued_at_s:
            raise ValueError("joint agency succession grant is not yet valid")
        if grant.valid_until_s is not None and now > grant.valid_until_s:
            self._active_succession_grants.pop(grant.grant_id, None)
            raise ValueError("joint agency succession grant expired")
        if state.assignment is not None:
            raise RuntimeError("joint agency succession position is no longer vacant")
        self._resolve_grantor_position(grant.grantor, grant.grantor_position)
        assignment = JointAssignment(
            grant.position, grant.successor, host, endpoint, information_source,
            state.last_assignment_revision + 1, True,
        )
        state.position_revision += 1
        state.assignment = assignment
        state.last_assignment_revision = assignment.revision
        state.endpoint_available = True
        # Appointment closes every pending choice for this vacancy.
        self._revoke_position_grants(grant.position)
        self._audit.append(JointAgencyAudit(
            "succession", grant.position, now, state.position_revision,
            assignment.revision, grant.reason, assignment.subject, grant_id=grant.grant_id, grantor=grant.grantor,
            grantor_position=grant.grantor_position,
        ))
        return assignment

    def issue_command_grant(
        self,
        *,
        grant_id: str,
        grantor: JointSubjectRef,
        source_position: JointPositionRef,
        target_position: JointPositionRef,
        scope: str,
        clock_s: float,
        valid_until_s: float | None,
        delegation_depth: int = 0,
    ) -> JointCommandGrant:
        source = self._require_position(source_position)
        target = self._require_position(target_position)
        if (source.assignment is None or not source.assignment.active
                or target.assignment is None or not target.assignment.active):
            raise RuntimeError("joint agency command grant requires active source and target")
        if not self._grantor_is_current(grantor, source.assignment):
            raise ValueError("joint agency command grantor is not the current source holder")
        grant = JointCommandGrant(
            grant_id, grantor, source_position, target_position, scope, clock_s,
            valid_until_s, target.position_revision, source.assignment.revision,
            target.assignment.revision, delegation_depth,
        )
        if grant.grant_id in self._active_command_grants:
            raise ValueError("joint agency command grant already active")
        self._active_command_grants[grant.grant_id] = grant
        return grant

    def delegate_command_grant(
        self,
        parent: JointCommandGrant,
        *,
        grant_id: str,
        grantor: JointSubjectRef,
        delegate_position: JointPositionRef,
        clock_s: float,
        valid_until_s: float | None,
        delegation_depth: int = 0,
    ) -> JointCommandGrant:
        """Narrow one live holder's authority to another explicit source.

        Target and exact scope are inherited, never supplied by the delegate.
        Every ancestor stays live at issue and use. Graph command edges and
        physical/native endpoint admission remain independent gates.
        """
        self._require_open()
        now = _clock(clock_s)
        if type(parent) is not JointCommandGrant or not self._command_grant_is_current(parent, now):
            raise ValueError("joint agency command parent is stale or revoked")
        source = self._require_position(parent.source_position)
        if not self._grantor_is_current(grantor, source.assignment):
            raise ValueError("joint agency command delegator is not the current holder")
        delegate = self._require_position(delegate_position)
        if delegate.assignment is None or not delegate.assignment.active or not delegate.endpoint_available:
            raise ValueError("joint agency command delegate is inactive or unavailable")
        ancestor = parent
        while ancestor is not None:
            if delegate_position in (ancestor.source_position, ancestor.target_position):
                raise ValueError("joint agency command delegation repeats a position")
            ancestor = ancestor.parent_grant
        grant = JointCommandGrant(
            grant_id, grantor, delegate_position, parent.target_position, parent.scope, now,
            valid_until_s, parent.position_revision, delegate.assignment.revision,
            parent.target_assignment_revision, delegation_depth, parent,
        )
        if grant.grant_id in self._active_command_grants:
            raise ValueError("joint agency command grant already active")
        self._active_command_grants[grant.grant_id] = grant
        return grant

    def revoke_command_grant(self, grant_id: str, *, clock_s: float, reason: str) -> None:
        """Withdraw the selected owner grant and all of its explicit descendants."""
        self._require_open()
        grant_id = _text(grant_id, "grant_id")
        grant = self._active_command_grants[grant_id]
        now, explanation = _clock(clock_s), _text(reason, "reason")
        if now < grant.issued_at_s:
            raise ValueError("joint agency command revocation precedes issue time")
        state = self._require_position(grant.source_position)
        self._remove_command_grants({grant_id})
        self._audit.append(JointAgencyAudit(
            "revoke_command_grant", state.position, now, state.position_revision,
            None if state.assignment is None else state.assignment.revision,
            explanation, None if state.assignment is None else state.assignment.subject,
            grant_id=grant.grant_id, grantor=grant.grantor,
            grantor_position=(grant.parent_grant or grant).source_position,
        ))

    def issue_information_grant(
        self,
        *,
        grant_id: str,
        grantor: JointSubjectRef,
        source_position: JointPositionRef,
        recipient_position: JointPositionRef,
        scope: str,
        classification_ceiling: str,
        clock_s: float,
        valid_until_s: float | None,
        view: JointInformationView | None = None,
        max_observation_age_s: float | None = None,
        minimum_confidence: float = 0.0,
        delivery_owner: JointInformationDeliveryOwner | None = None,
        grantor_position: JointPositionRef | None = None,
    ) -> JointInformationGrant:
        if delivery_owner is not None and not callable(getattr(delivery_owner, "confirms_information_delivery", None)):
            raise TypeError("joint agency information delivery owner required")
        source_state = self._require_position(source_position)
        recipient_state = self._require_position(recipient_position)
        if (source_state.assignment is None or not source_state.assignment.active
                or recipient_state.assignment is None or not recipient_state.assignment.active):
            raise RuntimeError("joint agency information grant requires active source and recipient")
        issuer = self._resolve_grantor_position(grantor, grantor_position)
        source = source_state.assignment.information_source
        grant = JointInformationGrant(
            grant_id, grantor, source_position, source,
            source_state.assignment.revision, recipient_position,
            recipient_state.assignment.revision, classification_ceiling, scope,
            clock_s, valid_until_s, view=view, grantor_position=issuer,
            max_observation_age_s=max_observation_age_s, minimum_confidence=minimum_confidence,
            requires_delivery=delivery_owner is not None,
        )
        if grant.grant_id in self._active_information_grants:
            raise ValueError("joint agency information grant already active")
        self._active_information_grants[grant.grant_id] = _InformationSelection(
            grant, ref(delivery_owner) if delivery_owner is not None else None,
        )
        return grant

    def admit_information_report(
        self,
        report: JointInformationReport,
        *,
        grant_id: str,
        recipient_position: JointPositionRef,
        scope: str,
        clock_s: float,
        source_position: JointPositionRef | None = None,
        delivery_owner: JointInformationDeliveryOwner | None = None,
    ) -> JointInformationAdmission:
        if type(report) is not JointInformationReport:
            raise TypeError("joint agency information report kind mismatch")
        recipient = self._require_position(recipient_position)
        if recipient.assignment is None or not recipient.assignment.active:
            raise ValueError("joint agency information recipient has no active assignment")
        selection = self._active_information_grants.get(_text(grant_id, "grant_id"))
        if selection is None:
            raise ValueError("joint agency information grant is missing or revoked")
        grant = selection.grant
        if grant.requires_delivery and selection.owner() is not delivery_owner:
            raise ValueError("joint agency information grant requires selected delivery owner")
        if source_position is not None and (type(source_position) is not JointPositionRef
                                            or grant.source_position != source_position):
            raise ValueError("joint agency information grant source position mismatch")
        if report.source_position != grant.source_position:
            raise ValueError("joint agency information report source position mismatch")
        source = self._require_position(grant.source_position)
        now = _clock(clock_s)
        if (
            grant.recipient_position != recipient_position
            or grant.recipient_assignment_revision != recipient.assignment.revision
            or source.assignment is None or not source.assignment.active
            or grant.source_assignment_revision != source.assignment.revision
            or grant.source != source.assignment.information_source
            or grant.source != report.source
            or grant.source_assignment_revision != report.source_assignment_revision
        ):
            raise ValueError("joint agency information grant is stale or source-mismatched")
        if not source.endpoint_available or not recipient.endpoint_available:
            raise ValueError("joint agency information endpoint is unavailable")
        self._resolve_grantor_position(grant.grantor, grant.grantor_position)
        if grant.scope != _text(scope, "scope"):
            raise ValueError("joint agency information grant scope mismatch")
        if now < grant.issued_at_s or (grant.valid_until_s is not None and now > grant.valid_until_s):
            raise ValueError("joint agency information grant is expired")
        if now < report.published_clock_s or (
            report.valid_until_s is not None and now > report.valid_until_s
        ):
            raise ValueError("joint agency information report is outside its validity window")
        if INFORMATION_CLASSIFICATION_RANK[report.classification] > INFORMATION_CLASSIFICATION_RANK[
            grant.classification_ceiling
        ]:
            raise ValueError("joint agency information report exceeds grant classification")
        # This is the recipient's acceptance window, not link TTL or publisher
        # expiry. Neither re-publication nor delivery restarts the observation clock.
        if grant.max_observation_age_s is not None and now - report.observation_clock_s > grant.max_observation_age_s:
            raise ValueError("joint agency information observation is too old")
        if report.confidence < grant.minimum_confidence:
            raise ValueError("joint agency information confidence below grant minimum")
        return JointInformationAdmission(report, grant.grant_id, recipient_position, now)

    def consume_information_admission(
        self, admission: JointInformationAdmission, *, scope: str, clock_s: float,
        source_position: JointPositionRef | None = None,
    ) -> Mapping[str, Any]:
        """Host whole-report read. A role-view grant never permits this path.

        An admission is detached evidence, not a lease. Even a reconstructed
        receipt must pass the same live owner check; it confers no lasting access,
        does not merge reports, and does not establish the report's truth.
        """
        grant = self._require_information_read(admission, scope, clock_s, source_position)
        if grant.view is not None:
            raise ValueError("joint agency information grant requires role view")
        return admission.report.payload

    def require_information_view(
        self, admission: JointInformationAdmission, *, scope: str, clock_s: float,
        source_position: JointPositionRef, view: JointInformationView,
    ) -> None:
        """Check the adapter's entire selection before it projects any values."""
        if type(view) is not JointInformationView or type(source_position) is not JointPositionRef:
            raise TypeError("joint agency information view or source position kind mismatch")
        grant = self._require_information_read(admission, scope, clock_s, source_position)
        ceiling = grant.view
        if ceiling is None or (view.role_id, view.view_id, view.schema_version) != (
            ceiling.role_id, ceiling.view_id, ceiling.schema_version,
        ):
            raise ValueError("joint agency information grant role or view mismatch")
        if not set(view.fields).issubset(ceiling.fields):
            raise ValueError("joint agency information view fields exceed grant")

    def _require_information_read(
        self, admission: JointInformationAdmission, scope: str, clock_s: float,
        source_position: JointPositionRef | None,
    ) -> JointInformationGrant:
        if type(admission) is not JointInformationAdmission:
            raise TypeError("joint agency information admission kind mismatch")
        now = _clock(clock_s)
        if now < admission.admitted_clock_s:
            raise ValueError("joint agency information consumption precedes admission")
        self._require_open()
        selection = self._active_information_grants.get(admission.grant_id)
        if selection is None:
            raise ValueError("joint agency information grant is missing or revoked")
        delivery = selection.owner()

        def check_grant() -> None:
            self.admit_information_report(
                admission.report, grant_id=admission.grant_id,
                recipient_position=admission.recipient_position, scope=scope, clock_s=now,
                source_position=source_position, delivery_owner=delivery,
            )

        check_grant()
        if delivery is not None:
            # Only the selected live receiver can confirm the actual admission.
            # Recheck all rights *after* this owner call, including same-ID
            # replacement during the callback. Possession of a DTO is not proof.
            if delivery.confirms_information_delivery(
                admission, agency=self, scope=_text(scope, "scope"), clock_s=now,
            ) is not True:
                raise ValueError("joint agency information delivery not confirmed")
            if self._active_information_grants.get(admission.grant_id) is not selection:
                raise ValueError("joint agency information grant changed during delivery check")
            check_grant()
        return selection.grant

    def revoke_information_grant(self, grant_id: str, *, clock_s: float, reason: str) -> None:
        self._require_open()
        grant_id = _text(grant_id, "grant_id")
        grant = self._active_information_grants[grant_id].grant
        now, explanation = _clock(clock_s), _text(reason, "reason")
        if now < grant.issued_at_s:
            raise ValueError("joint agency information revocation precedes issue time")
        state = self._require_position(grant.recipient_position)
        self._active_information_grants.pop(grant_id)
        self._audit.append(JointAgencyAudit(
            "revoke_information_grant", state.position, now, state.position_revision,
            None if state.assignment is None else state.assignment.revision,
            explanation, None if state.assignment is None else state.assignment.subject,
            grant_id=grant.grant_id, grantor=grant.grantor,
            grantor_position=grant.grantor_position,
        ))

    def has_command_authority(
        self, source_node_id: str, target_node_id: str, clock_s: float, *, scope: str,
    ) -> bool:
        """Current organizational right, not endpoint availability or permission to send."""
        return bool(self._command_selection(source_node_id, target_node_id, clock_s,
                                            scope=_text(scope, "scope"), require_endpoints=False))

    def authorize_command(
        self, source_node_id: str, target_node_id: str, clock_s: float, *, scope: str | None = None,
    ) -> bool:
        return bool(self._command_selection(source_node_id, target_node_id, clock_s, scope=scope))

    def _command_selection(
        self, source_node_id: str, target_node_id: str, clock_s: float, *, scope: str | None,
        require_endpoints: bool = True, selected: tuple[JointCommandGrant, ...] | None = None,
    ) -> tuple[JointCommandGrant, ...]:
        """All matching positive grants, never a last-writer or list-order winner.

        Rechecking a live selection can narrow it but cannot substitute another
        grant, including a byte-identical replacement with the same public ID.
        """
        self._require_open()
        source_id = self._node_to_position.get(_text(source_node_id, "source_node_id"))
        target_id = self._node_to_position.get(_text(target_node_id, "target_node_id"))
        if scope is not None:
            scope = _text(scope, "scope")
        if source_id is None or target_id is None:
            return ()
        now = _clock(clock_s)
        candidates = self._active_command_grants.values() if selected is None else selected
        return tuple(grant for grant in candidates if (
            grant.source_position == self._positions[source_id].position
            and grant.target_position == self._positions[target_id].position
            and (scope is None or grant.scope == scope)
            and self._command_grant_is_current(grant, now, require_endpoints=require_endpoints)
        ))

    def _command_grant_is_current(
        self, grant: JointCommandGrant, now: float, *, require_endpoints: bool = True,
    ) -> bool:
        # Iterative traversal: no callback, inferred graph edge or restored grant.
        # Exact object identity fences parent-id reuse and cross-owner lookalikes.
        while grant is not None:
            if self._active_command_grants.get(grant.grant_id) is not grant:
                return False
            source = self._positions[grant.source_position.position_id]
            target = self._positions[grant.target_position.position_id]
            if (source.assignment is None or not source.assignment.active
                    or target.assignment is None or not target.assignment.active
                    or (require_endpoints and (not source.endpoint_available or not target.endpoint_available))
                    or grant.position_revision != target.position_revision
                    or grant.source_assignment_revision != source.assignment.revision
                    or grant.target_assignment_revision != target.assignment.revision
                    or now < grant.issued_at_s
                    or (grant.valid_until_s is not None and now > grant.valid_until_s)):
                return False
            parent = grant.parent_grant
            grantor_position = source if parent is None else self._positions[parent.source_position.position_id]
            if (grantor_position.assignment is None
                    or not self._grantor_is_current(grant.grantor, grantor_position.assignment)):
                return False
            grant = parent
        return True

    def _remove_command_grants(self, removed: set[str]) -> None:
        # Children can outlive their parent's dictionary entry only as historical
        # values. Remove the complete descendant closure before reusing any id.
        while True:
            descendants = {
                key for key, grant in self._active_command_grants.items()
                if grant.parent_grant is not None and grant.parent_grant.grant_id in removed
            }
            if descendants <= removed:
                break
            removed.update(descendants)
        self._active_command_grants = {
            key: grant for key, grant in self._active_command_grants.items() if key not in removed
        }

    def close(self) -> None:
        self._closed = True
        self._active_command_grants.clear()
        self._active_succession_grants.clear()
        self._active_information_grants.clear()

    def _require_position(self, position: JointPositionRef) -> _PositionState:
        self._require_open()
        if type(position) is not JointPositionRef or position.owner_scope != self.owner_scope:
            raise ValueError("joint agency position owner scope mismatch")
        try:
            return self._positions[position.position_id]
        except KeyError as exc:
            raise KeyError("joint agency position is not registered") from exc

    def _require_current_assignment(self, state: _PositionState, revision: int) -> JointAssignment:
        if (type(revision) is not int or state.assignment is None or not state.assignment.active
                or state.assignment.revision != revision):
            raise ValueError("joint agency assignment is stale or inactive")
        return state.assignment

    def _require_scope(self, *scopes: str) -> None:
        if any(scope != self.owner_scope for scope in scopes):
            raise ValueError("joint agency reference owner scope mismatch")

    def _resolve_grantor_position(
        self, subject: JointSubjectRef, position: JointPositionRef | None,
    ) -> JointPositionRef:
        """Bind one issuing capacity, never whichever job the subject holds at read time."""
        if type(subject) is not JointSubjectRef:
            raise TypeError("joint agency grantor subject kind mismatch")
        self._require_scope(subject.owner_scope)
        if position is not None:
            state = self._require_position(position)
            if state.assignment is None or not self._grantor_is_current(subject, state.assignment):
                raise ValueError("joint agency grantor is not the current incumbent of the selected position")
            return state.position
        # Existing single-incumbency callers need not repeat the only possible
        # selection. A source, recipient or successor never chooses it for them.
        matches = [
            state.position for state in self._positions.values()
            if state.assignment is not None and self._grantor_is_current(subject, state.assignment)
        ]
        if not matches:
            raise ValueError("joint agency subject is not a current incumbent")
        if len(matches) != 1:
            raise ValueError("joint agency ambiguous grantor: select grantor_position")
        return matches[0]

    @staticmethod
    def _grantor_is_current(subject: JointSubjectRef, assignment: JointAssignment) -> bool:
        return type(subject) is JointSubjectRef and assignment.active and assignment.subject == subject

    def _revoke_position_grants(self, position: JointPositionRef) -> None:
        # A command grantor acts at the root source or a parent's source.
        # Removing the affected branch also retires every delegated descendant.
        self._remove_command_grants({
            key for key, grant in self._active_command_grants.items()
            if grant.source_position == position or grant.target_position == position
        })
        self._active_information_grants = {
            key: selection for key, selection in self._active_information_grants.items()
            if selection.grant.source_position != position and selection.grant.recipient_position != position
            and selection.grant.grantor_position != position
        }
        self._active_succession_grants = {
            key: grant for key, grant in self._active_succession_grants.items()
            if grant.position != position and grant.grantor_position != position
        }


__all__ = [
    "JointAgencyAudit",
    "JointAgencyCheckpoint",
    "JointAgencyOwner",
    "JointAssignment",
    "JointCommandGrant",
    "JointEndpointRef",
    "JointHostRef",
    "JointInformationSourceRef",
    "JointInformationAdmission",
    "JointInformationDeliveryOwner",
    "JointInformationGrant",
    "JointInformationReport",
    "JointInformationView",
    "JointPositionRef",
    "JointPositionSnapshot",
    "JointSubjectRef",
    "JointSuccessionGrant",
]
