"""Contract-based Policy admission pilot.

Policy is one algorithm-agnostic decision protocol. Field/action compatibility
and Agent authority are supplied by their owning catalogues and binding; this
module does not import Gym/SB3 or depend on a particular implementation stack.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import string
from typing import Any, Callable, Mapping, Protocol, Sequence, TYPE_CHECKING, runtime_checkable
from weakref import WeakValueDictionary

from python.composition.byte_facts import raw_sha256
from python.composition.declarations import ContentPin
from python.composition.values import freeze_metadata, inspect_field_keys

if TYPE_CHECKING:
    from .policy_checkpoint_resource import VerifiedCheckpointResource

@runtime_checkable
class Policy(Protocol):
    """Algorithm-agnostic decision component consumed by an Agent runtime.

    Implementations may use any algorithm, framework, language bridge or
    external service. The core contract is lifecycle plus an opaque
    observation-to-output transformation; domain owners define payloads and
    validate effects at their action endpoints.
    """

    def reset(self, *, context: Any) -> None: ...

    def decide(self, *, observation: Any, context: Any, dt: float) -> Any: ...

    def close(self) -> None: ...


SCHEMA_VERSION = "echelon_forge.policy_contract.v1"
CHECKPOINT_SCHEMA_VERSION = "echelon_forge.policy_checkpoint_binding.v1"
_CHECKPOINT_METADATA_FIELDS = (
    "schema_version",
    "checkpoint_ref",
    "artifact_sha256",
    "policy_id",
    "policy_version",
    "observation_view_ref",
    "observation_major",
    "observation_minor",
    "action_interface_ref",
    "action_major",
    "action_minor",
    "owner_ref",
)


@dataclass(frozen=True)
class FieldSpec:
    name: str
    schema: str
    shape: tuple[int, ...] = ()
    unit: str | None = None
    source_layer: str = "agent_observation"
    required: bool = True
    frame: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "shape", tuple(self.shape))
        if not self.name.strip() or not self.schema.strip():
            raise ValueError("field name and schema are required")
        if any(isinstance(dim, bool) or not isinstance(dim, int) or dim < 0 for dim in self.shape):
            raise ValueError("field shape must contain non-negative integers")
        if self.source_layer not in {"agent_observation", "belief", "world_truth", "diagnostics"}:
            raise ValueError(f"unsupported source_layer: {self.source_layer!r}")


@dataclass(frozen=True)
class ObservationContract:
    view_ref: str
    major: int
    minor: int
    required: tuple[FieldSpec, ...] = ()
    optional: tuple[FieldSpec, ...] = ()
    # Legacy field mappings remain valid for ordinary views. A selected live
    # owner may explicitly require its own source projection at consumption.
    requires_owner_input: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "required", tuple(self.required))
        object.__setattr__(self, "optional", tuple(self.optional))
        if not self.view_ref.strip() or self.major < 0 or self.minor < 0:
            raise ValueError("observation view identity/version is invalid")
        if type(self.requires_owner_input) is not bool:
            raise TypeError("requires_owner_input must be boolean")
        names = [field.name for field in self.required + self.optional]
        if len(names) != len(set(names)):
            raise ValueError("observation field names must be unique")


@dataclass(frozen=True)
class ActionContract:
    interface_ref: str
    major: int
    minor: int
    dimension: int
    authority_scope: str
    timing: str = "window"

    def __post_init__(self) -> None:
        if not self.interface_ref.strip() or self.major < 0 or self.minor < 0:
            raise ValueError("action interface identity/version is invalid")
        if (
            isinstance(self.dimension, bool)
            or not isinstance(self.dimension, int)
            or self.dimension < 0
        ):
            raise ValueError("action dimension must be non-negative")
        if self.timing not in {"window", "per_tick", "per_second"}:
            raise ValueError("unsupported action timing")
        if not self.authority_scope.strip():
            raise ValueError("authority_scope is required")


@dataclass(frozen=True)
class PolicyCheckpoint:
    """Owner-issued metadata for an external policy artifact.

    This records compatibility and content identity only.  Loading the model
    bytes and implementing the domain action endpoint remain owner operations.
    """

    checkpoint_ref: str
    artifact_sha256: str
    policy_id: str
    policy_version: str
    observation_view_ref: str
    observation_major: int
    observation_minor: int
    action_interface_ref: str
    action_major: int
    action_minor: int
    owner_ref: str
    schema_version: str = CHECKPOINT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        for field_name in (
            "checkpoint_ref",
            "policy_id",
            "policy_version",
            "observation_view_ref",
            "action_interface_ref",
            "owner_ref",
        ):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")
        if self.schema_version != CHECKPOINT_SCHEMA_VERSION:
            raise ValueError("unsupported policy checkpoint schema version")
        if not isinstance(self.artifact_sha256, str):
            raise ValueError("artifact_sha256 must be a 64-character hexadecimal digest")
        digest = self.artifact_sha256.lower()
        if len(digest) != 64 or any(character not in string.hexdigits for character in digest):
            raise ValueError("artifact_sha256 must be a 64-character hexadecimal digest")
        object.__setattr__(self, "artifact_sha256", digest)
        for field_name in (
            "observation_major",
            "observation_minor",
            "action_major",
            "action_minor",
        ):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{field_name} must be a non-negative integer")

    def as_dict(self) -> dict[str, object]:
        return {name: getattr(self, name) for name in _CHECKPOINT_METADATA_FIELDS}

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> PolicyCheckpoint:
        """Read exactly the exported static metadata, without granting admission.

        The schema version is mandatory in persisted metadata. Source and owner
        references are declarations, not evidence of their provenance. The
        result does not restore any receipt or establish replacement authority.
        """
        if not isinstance(value, Mapping):
            raise ValueError("policy.checkpoint_metadata_object_invalid")
        data = dict(value)
        if any(not isinstance(key, str) for key in data):
            raise ValueError("policy.checkpoint_metadata_key_invalid")
        facts = inspect_field_keys(data, _CHECKPOINT_METADATA_FIELDS)
        if not facts.exact:
            raise ValueError(
                "policy.checkpoint_metadata_fields_invalid:"
                f"missing={sorted(facts.missing)},unexpected={sorted(facts.unexpected)}"
            )
        return cls(**data)

    def verified_artifact_bytes(self, artifact: bytes | bytearray | memoryview) -> bytes:
        """Return a detached immutable byte value matching the declared digest.

        This is a static content-identity check only. It neither selects nor
        trusts a source, invokes an owner, nor confers an admission receipt.
        """
        if not isinstance(artifact, (bytes, bytearray, memoryview)):
            raise PolicyCheckpointLoadError("policy.checkpoint_artifact_bytes_invalid")
        try:
            payload = bytes(artifact)
        except (TypeError, ValueError) as exc:
            raise PolicyCheckpointLoadError("policy.checkpoint_artifact_bytes_invalid") from exc
        digest = raw_sha256(payload)
        if digest != self.artifact_sha256:
            raise PolicyCheckpointLoadError(
                "policy.checkpoint_artifact_digest_mismatch:"
                f"{digest}!={self.artifact_sha256}"
            )
        return payload


class PolicyCheckpointLoadError(ValueError):
    """Raised for checkpoint byte verification or owner handoff failures."""


def load_policy_checkpoint(
    checkpoint: PolicyCheckpoint,
    artifact: bytes | bytearray | memoryview,
    *,
    owner_loader: Callable[[bytes], Any],
) -> Any:
    """Verify checkpoint bytes, then delegate model loading to the owner.

    The contract layer owns byte identity and the model protocol boundary. It
    deliberately does not deserialize frameworks, import model code, or create
    an action endpoint; ``owner_loader`` remains responsible for those domain
    operations and receives an immutable byte copy only after digest checking.
    Inputs must be one of the declared byte types: bytes, bytearray or
    memoryview. Other values are rejected rather than coerced with bytes().
    """

    if not isinstance(checkpoint, PolicyCheckpoint):
        raise TypeError("policy checkpoint loader requires PolicyCheckpoint")
    if not callable(owner_loader):
        raise TypeError("policy checkpoint owner_loader must be callable")
    # Use the static owner contract, not a subclass-specific implementation.
    payload = PolicyCheckpoint.verified_artifact_bytes(checkpoint, artifact)
    try:
        model = owner_loader(payload)
    except Exception as exc:  # pragma: no cover - owner-specific failure
        raise PolicyCheckpointLoadError("policy.checkpoint_owner_load_failed") from exc
    if not all(callable(getattr(model, name, None)) for name in ("reset", "decide", "close")):
        raise PolicyCheckpointLoadError("policy.checkpoint_owner_model_protocol_invalid")
    return model


@dataclass(frozen=True)
class OwnerObservationProjection:
    """A trusted selected observation owner's point-in-time input projection.

    Only the owner callback retained by a checked admission may issue this
    result to the runtime. The numeric fields still pass the existing Policy
    projection. This is not an authority grant, lease, or transferable state.
    """

    values: Mapping[str, Any]
    source_facts: Mapping[str, Any]
    require_current: Callable[[], None]


@dataclass(frozen=True)
class _AdmissionValidationToken:
    """In-process bug-detection receipt, not a secret or a security capability.

    Bind the complete descriptor and owner binding to the admission snapshot.
    This catches accidental construction, dataclass replacement and stale reuse.
    External bytes never supply this token; same-process code can manufacture
    it or mutate Python objects and is trusted. See the Policy ADR threat model.
    """

    policy: PolicyDescriptor
    binding: AgentBinding
    schema_version: str
    admitted: bool
    policy_id: str
    diagnostics: tuple[str, ...]
    checkpoint: PolicyCheckpoint | None
    observation_view_ref: str | None
    observation_view_schema_version: str | None
    observation_input_admitter: Callable[[Any], OwnerObservationProjection] | None
    observation_owner_input_required: bool


@dataclass(frozen=True)
class PolicyDescriptor:
    """Stable Policy identity and owner-negotiated I/O contract.

    Algorithm taxonomy is deliberately absent. Optional metadata is opaque to
    admission, selection, dispatch and authorization.
    """

    policy_id: str
    version: str
    observation: ObservationContract
    action: ActionContract
    stateful: bool = False
    decision_period_s: float | None = None
    checkpoint: PolicyCheckpoint | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.policy_id.strip() or not self.version.strip():
            raise ValueError("policy identity is required")
        if not isinstance(self.metadata, Mapping):
            raise TypeError("policy metadata must be a mapping")
        object.__setattr__(self, "metadata", freeze_metadata(self.metadata))
        if self.decision_period_s is not None and (
            not math.isfinite(self.decision_period_s) or self.decision_period_s <= 0
        ):
            raise ValueError("decision_period_s must be positive")
        if self.checkpoint is not None:
            if not isinstance(self.checkpoint, PolicyCheckpoint):
                raise TypeError("checkpoint must be a PolicyCheckpoint")
            if self.checkpoint.policy_id != self.policy_id:
                raise ValueError("checkpoint policy_id does not match policy")
            if self.checkpoint.policy_version != self.version:
                raise ValueError("checkpoint policy_version does not match policy")
            if (
                self.checkpoint.observation_view_ref != self.observation.view_ref
                or self.checkpoint.observation_major != self.observation.major
                or self.checkpoint.observation_minor != self.observation.minor
            ):
                raise ValueError("checkpoint observation contract does not match policy")
            if (
                self.checkpoint.action_interface_ref != self.action.interface_ref
                or self.checkpoint.action_major != self.action.major
                or self.checkpoint.action_minor != self.action.minor
            ):
                raise ValueError("checkpoint action contract does not match policy")


@dataclass(frozen=True)
class AgentBinding:
    role_id: str
    allowed_source_layers: frozenset[str]
    allowed_action_interfaces: frozenset[str]
    allowed_authority_scopes: frozenset[str]

    def __post_init__(self) -> None:
        if not isinstance(self.role_id, str) or not self.role_id.strip():
            raise ValueError("agent binding role_id must be non-empty")
        object.__setattr__(self, "role_id", self.role_id.strip())
        for name in (
            "allowed_source_layers", "allowed_action_interfaces", "allowed_authority_scopes"
        ):
            values = frozenset(str(value).strip() for value in getattr(self, name))
            if any(not value for value in values):
                raise ValueError(f"agent binding {name} must contain non-empty values")
            object.__setattr__(self, name, values)


@dataclass(frozen=True)
class PolicyAdmission:
    admitted: bool
    policy_id: str
    diagnostics: tuple[str, ...]
    schema_version: str = SCHEMA_VERSION
    checkpoint: PolicyCheckpoint | None = None
    observation_view_ref: str | None = None
    observation_view_schema_version: str | None = None
    _validation_marker: _AdmissionValidationToken | None = field(
        default=None, repr=False, compare=False
    )
    _observation_input_admitter: Callable[[Any], OwnerObservationProjection] | None = field(
        default=None, repr=False, compare=False
    )
    observation_owner_input_required: bool = False

    def as_dict(self) -> dict[str, object]:
        # Evidence only: serialized admission is never a transferable receipt.
        evidence = {
            "schema_version": self.schema_version,
            "admitted": self.admitted,
            "policy_id": self.policy_id,
            "diagnostics": list(self.diagnostics),
            "checkpoint": None if self.checkpoint is None else self.checkpoint.as_dict(),
            "observation_view_ref": self.observation_view_ref,
            "observation_view_schema_version": self.observation_view_schema_version,
        }
        # Existing detached evidence remains byte-compatible when the
        # view uses ordinary field mappings.
        if self.observation_owner_input_required:
            evidence["observation_owner_input_required"] = True
        return evidence


def validate_policy_admission(
    policy: PolicyDescriptor,
    admission: PolicyAdmission,
    *,
    binding: AgentBinding | None = None,
) -> AgentBinding:
    """Check receipt consistency, without repeating owner catalogue negotiation.

    A changed descriptor or owner binding needs a fresh ``admit_policy`` call.
    This receipt has no revocation service: live rights remain the action
    owner's per-decision responsibility. It does not authenticate Python code.
    """
    if not isinstance(policy, PolicyDescriptor) or not isinstance(admission, PolicyAdmission):
        raise TypeError("policy admission requires PolicyDescriptor and PolicyAdmission")
    if not admission.admitted or admission.policy_id != policy.policy_id:
        raise ValueError("policy.runtime_binding_not_admitted")
    marker = admission._validation_marker
    if not isinstance(marker, _AdmissionValidationToken):
        raise ValueError("policy.runtime_binding_admission_not_owner_validated")
    expected = _AdmissionValidationToken(
        policy=marker.policy,
        binding=marker.binding,
        schema_version=admission.schema_version,
        admitted=admission.admitted,
        policy_id=admission.policy_id,
        diagnostics=admission.diagnostics,
        checkpoint=admission.checkpoint,
        observation_view_ref=admission.observation_view_ref,
        observation_view_schema_version=admission.observation_view_schema_version,
        observation_input_admitter=admission._observation_input_admitter,
        observation_owner_input_required=admission.observation_owner_input_required,
    )
    if (
        admission.schema_version != SCHEMA_VERSION
        or marker != expected
        or marker.observation_input_admitter is not admission._observation_input_admitter
        or admission.observation_owner_input_required is not policy.observation.requires_owner_input
    ):
        raise ValueError("policy.runtime_binding_admission_not_owner_validated")
    if admission.checkpoint != policy.checkpoint:
        raise ValueError("policy.runtime_binding_checkpoint_mismatch")
    if marker.policy != policy:
        raise ValueError("policy.runtime_binding_policy_mismatch")
    if binding is not None and marker.binding != binding:
        raise ValueError("policy.runtime_binding_owner_binding_mismatch")
    return marker.binding


def _validate_action_bounds(bounds: Sequence[tuple[float, float]]) -> None:
    for pair in bounds:
        if len(pair) != 2:
            raise ValueError("owner action bounds must be finite and ordered")
        low, high = pair
        try:
            invalid = (
                isinstance(low, bool) or isinstance(high, bool)
                or not math.isfinite(low) or not math.isfinite(high) or low > high
            )
        except (TypeError, ValueError):
            invalid = True
        if invalid:
            raise ValueError("owner action bounds must be finite and ordered")


@dataclass(frozen=True)
class _CheckpointModelSource:
    """Construction data only; loading follows the single binding-input gate."""

    artifact: bytes | bytearray | memoryview
    owner_loader: Callable[[bytes], Any]


@dataclass(frozen=True)
class _CheckpointResourceModelSource:
    """Selected static resource plus independent inputs from the runtime owner."""

    resource: VerifiedCheckpointResource
    expected_descriptor_pin: ContentPin
    expected_binding: AgentBinding
    owner_loader: Callable[[bytes], Any]

    def verified_artifact(self, checkpoint: PolicyCheckpoint) -> bytes:
        # The static module owns the existing descriptor/byte grammar and also
        # uses PolicyCheckpoint. Defer its import to avoid an import-time cycle.
        from .policy_checkpoint_resource import (
            VerifiedCheckpointResource,
            verify_checkpoint_resource,
        )

        resource = self.resource
        if not isinstance(resource, VerifiedCheckpointResource) or type(resource.data) is not bytes:
            raise PolicyCheckpointLoadError("policy.checkpoint_resource_value_invalid")
        # A constructible static value is not a receipt. Re-derive the exact
        # declaration from the raw bytes, the owner's selection, and admission.
        try:
            verified = verify_checkpoint_resource(
                resource.descriptor_bytes, resource.data,
                expected_descriptor_pin=self.expected_descriptor_pin,
                expected_metadata=checkpoint,
            )
        except PolicyCheckpointLoadError:
            raise
        except ValueError as exc:
            raise PolicyCheckpointLoadError(str(exc)) from exc
        if verified != resource:
            raise PolicyCheckpointLoadError("policy.checkpoint_resource_value_mismatch")
        return verified.data


class PolicyRuntimeBinding:
    """Bind one admitted Policy to an existing decision-model lifecycle.

    The wrapper owns contract checks and observation provenance only. The
    wrapped model remains the owner of reset/decision/close behavior and its
    action DTO; no second runtime or action interface is introduced. The
    admitted identity and model cannot be replaced or copied through this
    wrapper. Closing is terminal; this is not a process-isolation mechanism.
    """

    # Non-owning census of actual wrappers, used only to refuse destructive
    # roster maintenance when a known binding shares the same model object.
    # It never issues identity, admission or exclusivity and preserves the
    # preexisting ability to construct/operate multiple wrappers.
    _known_bindings: WeakValueDictionary[int, PolicyRuntimeBinding] = WeakValueDictionary()

    def __init__(
        self,
        policy: PolicyDescriptor,
        admission: PolicyAdmission,
        model: Any,
        *,
        bounds: Sequence[tuple[float, float]],
        timing: str,
        optional_defaults: Mapping[str, Any] | None = None,
        observation_projector: Callable[[tuple[Any, ...], tuple[str, ...]], Any] | None = None,
        action_values: Callable[[Any], Sequence[float]] | None = None,
        action_authorizer: Callable[[Any, Mapping[str, Any], float], Sequence[str] | str | bool | None]
        | None = None,
        action_projector: Callable[[Any], Any] | None = None,
    ) -> None:
        frozen_bounds = tuple(tuple(pair) for pair in bounds)
        expected_binding = None
        resource_pin = None
        if isinstance(model, _CheckpointResourceModelSource):
            expected_binding = model.expected_binding
            if not isinstance(expected_binding, AgentBinding):
                raise TypeError("policy checkpoint resource requires expected AgentBinding")
        self._validate_binding_inputs(
            policy, admission, bounds=frozen_bounds, timing=timing,
            observation_projector=observation_projector, action_values=action_values,
            action_authorizer=action_authorizer, action_projector=action_projector,
            expected_binding=expected_binding,
        )
        if (
            policy.observation.requires_owner_input
            and getattr(self.decide, "__func__", None) is not PolicyRuntimeBinding.decide
        ):
            raise TypeError("policy.observation_owner_input_override_unsupported")
        frozen_defaults = dict(optional_defaults or {})
        if isinstance(model, (_CheckpointModelSource, _CheckpointResourceModelSource)):
            if policy.checkpoint is None:
                raise PolicyCheckpointLoadError("policy.checkpoint_required_for_artifact_binding")
            if isinstance(model, _CheckpointResourceModelSource):
                artifact = model.verified_artifact(policy.checkpoint)
                resource_pin = model.expected_descriptor_pin
            else:
                artifact = model.artifact
            model = load_policy_checkpoint(
                policy.checkpoint, artifact, owner_loader=model.owner_loader,
            )
        elif not all(callable(getattr(model, name, None)) for name in ("reset", "decide", "close")):
            raise TypeError("policy runtime model must implement reset/decide/close")
        self._policy = policy
        self._admission = admission
        self._model = model
        self._checkpoint_resource_pin = resource_pin
        self._closed = False
        # One inert owner-issued identity per completed reset. This is not
        # model state, a persistent identifier, or an exclusive owner lease.
        self._completed_reset_epoch: object | None = None
        self._reset_active = False
        self._lifecycle_used = False
        self._decision_depth = 0
        # Existing scheduler wrappers, not a lease or a separate owner registry.
        # A scoped replacement cannot dispose a binding shared by known wrappers.
        self._scheduler_owners: WeakValueDictionary[int, Any] = WeakValueDictionary()
        self.bounds = frozen_bounds
        self.timing = timing
        self.optional_defaults = frozen_defaults
        self._observation_projector = (
            (lambda values, _sources: values)
            if observation_projector is None else observation_projector
        )
        self._action_values = self._default_action_values if action_values is None else action_values
        self._action_authorizer = action_authorizer
        self._action_projector = (lambda value: value) if action_projector is None else action_projector
        PolicyRuntimeBinding._known_bindings[id(self)] = self

    def _has_known_model_alias(self) -> bool:
        return any(
            other is not self and other._model is self._model
            for other in tuple(PolicyRuntimeBinding._known_bindings.values())
        )

    @staticmethod
    def _validate_binding_inputs(
        policy: PolicyDescriptor, admission: PolicyAdmission, *,
        bounds: Sequence[tuple[float, float]], timing: str,
        observation_projector: Any, action_values: Any,
        action_authorizer: Any, action_projector: Any,
        expected_binding: AgentBinding | None = None,
    ) -> None:
        """Shared admission checks that must precede external model loading."""
        validate_policy_admission(policy, admission, binding=expected_binding)
        if timing != policy.action.timing:
            raise ValueError("policy.action_timing_mismatch:action.timing")
        if len(bounds) != policy.action.dimension:
            raise ValueError("policy.action_dimension_mismatch:action.bounds")
        _validate_action_bounds(bounds)
        for name, callback in (
            ("observation_projector", observation_projector), ("action_values", action_values),
            ("action_authorizer", action_authorizer), ("action_projector", action_projector),
        ):
            if callback is not None and not callable(callback):
                raise TypeError(f"policy {name} must be callable")

    @classmethod
    def from_checkpoint_artifact(
        cls,
        policy: PolicyDescriptor,
        admission: PolicyAdmission,
        artifact: bytes | bytearray | memoryview,
        *,
        owner_loader: Callable[[bytes], Any],
        bounds: Sequence[tuple[float, float]],
        timing: str,
        optional_defaults: Mapping[str, Any] | None = None,
        observation_projector: Callable[[tuple[Any, ...], tuple[str, ...]], Any] | None = None,
        action_values: Callable[[Any], Sequence[float]] | None = None,
        action_authorizer: Callable[[Any, Mapping[str, Any], float], Sequence[str] | str | bool | None]
        | None = None,
        action_projector: Callable[[Any], Any] | None = None,
    ) -> "PolicyRuntimeBinding":
        """Check binding inputs before any owner loader can observe the bytes.

        Both constructors use one binding-input gate. The private source is
        construction data, not a lifecycle wrapper or a validation bypass.
        Digest and returned-model checks remain the loader's responsibility.
        """

        return cls(
            policy,
            admission,
            _CheckpointModelSource(artifact, owner_loader),
            bounds=bounds,
            timing=timing,
            optional_defaults=optional_defaults,
            observation_projector=observation_projector,
            action_values=action_values,
            action_authorizer=action_authorizer,
            action_projector=action_projector,
        )

    @classmethod
    def from_checkpoint_resource(
        cls,
        policy: PolicyDescriptor,
        admission: PolicyAdmission,
        resource: VerifiedCheckpointResource,
        *,
        expected_descriptor_pin: ContentPin,
        expected_binding: AgentBinding,
        owner_loader: Callable[[bytes], Any],
        bounds: Sequence[tuple[float, float]],
        timing: str,
        optional_defaults: Mapping[str, Any] | None = None,
        observation_projector: Callable[[tuple[Any, ...], tuple[str, ...]], Any] | None = None,
        action_values: Callable[[Any], Sequence[float]] | None = None,
        action_authorizer: Callable[[Any, Mapping[str, Any], float], Sequence[str] | str | bool | None]
        | None = None,
        action_projector: Callable[[Any], Any] | None = None,
    ) -> "PolicyRuntimeBinding":
        """Consume exact resource bytes through the existing admitted owner path.

        The owner must independently select the descriptor pin and AgentBinding;
        neither the resource nor its declaration can supply admission or select
        an owner. The common constructor first checks admission and binding,
        then re-verifies the static resource against the admitted checkpoint
        and selected pin, and only then delegates to the existing loader.
        """
        return cls(
            policy,
            admission,
            _CheckpointResourceModelSource(
                resource, expected_descriptor_pin, expected_binding, owner_loader,
            ),
            bounds=bounds,
            timing=timing,
            optional_defaults=optional_defaults,
            observation_projector=observation_projector,
            action_values=action_values,
            action_authorizer=action_authorizer,
            action_projector=action_projector,
        )

    @property
    def policy(self) -> PolicyDescriptor:
        return self._policy

    @property
    def admission(self) -> PolicyAdmission:
        return self._admission

    @property
    def model(self) -> Any:
        return self._model

    @property
    def checkpoint_resource_pin(self) -> ContentPin | None:
        """The independently selected pin, when a resource was consumed."""
        return self._checkpoint_resource_pin

    def _admitted_checkpoint_resource_pins(self) -> tuple[ContentPin, ContentPin] | None:
        """The exact static selection consumed by this open binding, not live state.

        The resource constructor verified both raw-byte identities before the
        owner loading seam. Other construction paths do not prove descriptor
        selection. Callers must separately validate the current assignment.
        """
        self._require_open()
        descriptor_pin = self._checkpoint_resource_pin
        checkpoint = self.admission.checkpoint
        if descriptor_pin is None or checkpoint is None:
            return None
        return descriptor_pin, ContentPin(descriptor_pin.profile, checkpoint.artifact_sha256)

    @property
    def closed(self) -> bool:
        return self._closed

    def __copy__(self) -> PolicyRuntimeBinding:
        raise TypeError("policy.runtime_binding_not_copyable")

    def __deepcopy__(self, memo: dict[int, Any]) -> PolicyRuntimeBinding:
        raise TypeError("policy.runtime_binding_not_copyable")

    def __reduce_ex__(self, protocol: int) -> Any:
        raise TypeError("policy.runtime_binding_not_transferable")

    def _require_open(self) -> None:
        if self._closed:
            raise RuntimeError("policy.runtime_binding_closed")

    def validate_agent_binding(self, *, role_id: str, authority_scope: str) -> None:
        """Reject reuse under a runtime role/scope other than the admitted owner."""
        self._require_open()
        owner = validate_policy_admission(self.policy, self.admission)
        if owner.role_id != role_id:
            raise ValueError("policy.runtime_binding_owner_role_mismatch")
        if authority_scope != "unspecified" and authority_scope != self.policy.action.authority_scope:
            raise ValueError("policy.runtime_binding_owner_authority_mismatch")

    @staticmethod
    def _default_action_values(action: Any) -> Sequence[float]:
        if isinstance(action, (str, bytes)) or not isinstance(action, Sequence):
            raise TypeError("policy action extractor is required for non-sequence owner actions")
        return action

    def _current_reset_epoch(self) -> object | None:
        """Private owner seam for a live scheduler assignment lookup."""
        return None if self._closed or self._reset_active else self._completed_reset_epoch

    def reset(self, *, context: Any) -> None:
        self._require_open()
        if self._reset_active:
            raise RuntimeError("policy.runtime_binding_reset_in_progress")
        # Reset replaces the usable assignment epoch even with the same seed.
        # A failure after mutation cannot certify the previous epoch, and a
        # nested request cannot publish an epoch during the outer callback.
        self._completed_reset_epoch = None
        self._lifecycle_used = True
        self._reset_active = True
        try:
            self.model.reset(context=context)
            if not self._closed:
                self._completed_reset_epoch = object()
        finally:
            self._reset_active = False

    def decide(self, *, observation: Any, context: Any, dt: float) -> Any:
        return self._decide_impl(observation=observation, context=context, dt=dt)

    def _decide_for_assignment(
        self, *, observation: Any, context: Any, dt: float,
        check_assignment: Callable[[], None],
    ) -> Any:
        """Use the existing scheduled owner fence between binding callbacks."""
        decide = self.decide
        if getattr(decide, "__func__", None) is not PolicyRuntimeBinding.decide:
            # Preserve an explicit public method override as an opaque owner
            # call. Its internals remain outside this binding's fence; the
            # scheduler still checks its entry epoch before/after the call.
            return decide(observation=observation, context=context, dt=dt)
        return self._decide_impl(
            observation=observation, context=context, dt=dt,
            check_assignment=check_assignment,
        )

    def _decide_impl(
        self, *, observation: Any, context: Any, dt: float,
        check_assignment: Callable[[], None] | None = None,
    ) -> Any:
        self._require_open()
        self._lifecycle_used = True
        self._decision_depth += 1
        try:
            return self._decide_owner_impl(
                observation=observation, context=context, dt=dt,
                check_assignment=check_assignment,
            )
        finally:
            self._decision_depth -= 1

    def _decide_owner_impl(
        self, *, observation: Any, context: Any, dt: float,
        check_assignment: Callable[[], None] | None,
    ) -> Any:
        def check_source_context() -> None:
            if check_assignment is not None:
                check_assignment()
            self._require_open()

        projected, sources, owner_input = _prepare_policy_observation(
            self.policy,
            self.admission,
            observation,
            optional_defaults=self.optional_defaults,
            check_source_context=check_source_context,
        )

        def check_input_and_assignment() -> None:
            if owner_input is not None:
                check_source_context()
                owner_input.require_current()
                check_source_context()
            elif check_assignment is not None:
                check_assignment()

        check_input_and_assignment()
        owner_observation = self._observation_projector(projected, sources)
        check_input_and_assignment()
        model_context = dict(context) if isinstance(context, Mapping) else {}
        model_context.update(
            {
                "policy_id": self.policy.policy_id,
                "policy_version": self.policy.version,
                "observation_provenance": sources,
            }
        )
        if self.admission.observation_view_ref is not None:
            model_context.update(
                {
                    "policy_observation_view_ref": self.admission.observation_view_ref,
                    "policy_observation_view_schema_version": (
                        self.admission.observation_view_schema_version
                    ),
                }
            )
        if owner_input is not None:
            model_context["observation_owner_source"] = owner_input.source_facts
        if self.admission.checkpoint is not None:
            model_context.update(
                {
                    "policy_checkpoint_ref": self.admission.checkpoint.checkpoint_ref,
                    "policy_checkpoint_sha256": self.admission.checkpoint.artifact_sha256,
                    "policy_checkpoint_owner": self.admission.checkpoint.owner_ref,
                }
            )
        check_input_and_assignment()
        action = self.model.decide(
            observation=owner_observation,
            context=model_context,
            dt=dt,
        )
        check_input_and_assignment()
        action_values = self._action_values(action)
        check_input_and_assignment()
        errors = validate_policy_action(
            self.policy,
            action_values,
            bounds=self.bounds,
            timing=self.timing,
        )
        if errors:
            raise ValueError(";".join(errors))
        check_input_and_assignment()
        if self._action_authorizer is not None:
            try:
                owner_errors = self._action_authorizer(action, model_context, dt)
            except Exception as exc:  # pragma: no cover - owner-specific failure
                raise ValueError("policy.action_owner_validation_failed") from exc
            check_input_and_assignment()
            if owner_errors is False:
                owner_errors = ("policy.action_owner_rejected",)
            elif owner_errors is True or owner_errors is None:
                owner_errors = ()
            elif isinstance(owner_errors, str):
                owner_errors = (owner_errors,)
            else:
                try:
                    owner_errors = tuple(str(error) for error in owner_errors)
                except TypeError as exc:
                    raise TypeError(
                        "policy action_authorizer must return bool, str, sequence or None"
                    ) from exc
            if owner_errors:
                raise ValueError(";".join(owner_errors))
        check_input_and_assignment()
        output = self._action_projector(action)
        check_input_and_assignment()
        return output

    def close(self) -> None:
        # A failed disposal is still terminal and propagated to the caller.
        # Retrying may release an already partly-disposed owner resource.
        if self._closed:
            return
        self._closed = True
        self._completed_reset_epoch = None
        self.model.close()


def _version_diagnostic(
    path: str, expected_major: int, actual_major: int, expected_minor: int, actual_minor: int
) -> str | None:
    if expected_major != actual_major:
        return f"policy.version_major_mismatch:{path}:{expected_major}!={actual_major}"
    if actual_minor < expected_minor:
        return f"policy.version_minor_too_old:{path}:{actual_minor}<{expected_minor}"
    return None


def _schema_version_parts(version: Any) -> tuple[int, int] | None:
    text = str(version)
    major_text, separator, minor_text = text.partition(".")
    if not separator or not major_text.isdecimal() or not minor_text.isdecimal():
        return None
    return int(major_text), int(minor_text)


def _admit_selected_observation_view(
    observation_view: Any,
    observation_view_admitter: Callable[[Any], Any] | None = None,
) -> tuple[str, str, tuple[int, int]]:
    """Admit an observation view through an injected owner seam.

    The neutral contract performs only shape checks when no owner callback is
    supplied.  Runtime adapters can inject their maintained owner validator
    without making this contracts package import a runtime implementation.
    """

    try:
        admitted = (
            observation_view
            if observation_view_admitter is None
            else observation_view_admitter(observation_view)
        )
        schema_version = str(getattr(admitted, "schema_version", ""))
        version = _schema_version_parts(schema_version)
        if version is None or version[0] != 1:
            raise ValueError("observation view schema version must be a valid 1.x value")
        if not str(getattr(admitted, "view_id", "")):
            raise ValueError("observation view must declare a non-empty view_id")
    except Exception as exc:
        raise ValueError(f"policy.observation_view_invalid:{exc}") from exc
    return str(admitted.view_id), schema_version, version


def admit_policy(
    policy: PolicyDescriptor,
    binding: AgentBinding,
    *,
    field_catalogue: Mapping[str, FieldSpec],
    observation_version: tuple[int, int],
    action_versions: Mapping[str, tuple[int, int]],
    action_dimensions: Mapping[str, int],
    action_timings: Mapping[str, str] | None = None,
    checkpoint: PolicyCheckpoint | None = None,
    observation_view: Any | None = None,
    observation_view_admitter: Callable[[Any], Any] | None = None,
    observation_input_admitter: Callable[[Any], OwnerObservationProjection] | None = None,
) -> PolicyAdmission:
    """Validate policy/Agent compatibility before any runtime side effect."""

    diagnostics: list[str] = []
    if policy.checkpoint is None:
        if checkpoint is not None:
            diagnostics.append("policy.checkpoint_unexpected")
    elif checkpoint is None:
        diagnostics.append("policy.checkpoint_missing")
    elif checkpoint != policy.checkpoint:
        diagnostics.append("policy.checkpoint_identity_mismatch")
    if policy.observation.requires_owner_input:
        if (
            observation_view is None
            or not callable(observation_view_admitter)
            or not callable(observation_input_admitter)
        ):
            diagnostics.append("policy.observation_owner_input_missing")
    elif observation_input_admitter is not None:
        diagnostics.append("policy.observation_owner_input_unexpected")
    admitted_view_ref: str | None = None
    admitted_view_schema_version: str | None = None
    effective_observation_version = observation_version
    if observation_view is not None:
        try:
            admitted_view_ref, admitted_view_schema_version, view_version = (
                _admit_selected_observation_view(
                    observation_view, observation_view_admitter
                )
            )
        except ValueError as exc:
            diagnostics.append(str(exc))
        else:
            if admitted_view_ref != policy.observation.view_ref:
                diagnostics.append(
                    "policy.observation_view_ref_mismatch:"
                    f"{policy.observation.view_ref}!={admitted_view_ref}"
                )
            if view_version != observation_version:
                diagnostics.append(
                    "policy.observation_view_version_mismatch:"
                    f"{observation_version}!={view_version}"
                )
            effective_observation_version = view_version
    version_error = _version_diagnostic(
        "observation",
        policy.observation.major,
        effective_observation_version[0],
        policy.observation.minor,
        effective_observation_version[1],
    )
    if version_error:
        diagnostics.append(version_error)
    for group, fields in (
        ("required", policy.observation.required), ("optional", policy.observation.optional),
    ):
        for field in fields:
            path = f"observation.{group}.{field.name}"
            available = field_catalogue.get(field.name)
            if available is None:
                if group == "required":
                    diagnostics.append(f"policy.required_field_missing:{path}")
                continue
            if (
                available.schema, available.shape, available.unit,
                available.source_layer, available.frame,
            ) != (field.schema, field.shape, field.unit, field.source_layer, field.frame):
                diagnostics.append(f"policy.field_semantics_mismatch:{path}")
            if available.source_layer not in binding.allowed_source_layers:
                diagnostics.append(f"policy.field_source_unauthorized:{path}")
    action_version = action_versions.get(policy.action.interface_ref)
    if action_version is None:
        diagnostics.append(
            f"policy.action_interface_unknown:action.interface_ref.{policy.action.interface_ref}"
        )
    else:
        version_error = _version_diagnostic(
            "action", policy.action.major, action_version[0], policy.action.minor, action_version[1]
        )
        if version_error:
            diagnostics.append(version_error)
        dimension = action_dimensions.get(policy.action.interface_ref)
        if dimension is None:
            diagnostics.append(
                f"policy.action_dimension_missing:action.dimension.{policy.action.interface_ref}"
            )
        elif dimension != policy.action.dimension:
            diagnostics.append(
                f"policy.action_dimension_mismatch:action.dimension:{policy.action.dimension}!={dimension}"
            )
    if policy.action.interface_ref not in binding.allowed_action_interfaces:
        diagnostics.append(
            f"policy.action_interface_unauthorized:action.interface_ref.{policy.action.interface_ref}"
        )
    if policy.action.authority_scope not in binding.allowed_authority_scopes:
        diagnostics.append(
            f"policy.authority_scope_unauthorized:action.authority_scope.{policy.action.authority_scope}"
        )
    if (
        action_timings is not None
        and action_timings.get(policy.action.interface_ref) != policy.action.timing
    ):
        diagnostics.append("policy.action_timing_mismatch:action.timing")
    admitted = not diagnostics
    admitted_checkpoint = checkpoint if checkpoint == policy.checkpoint else None
    return PolicyAdmission(
        admitted,
        policy.policy_id,
        tuple(diagnostics),
        checkpoint=admitted_checkpoint,
        observation_view_ref=admitted_view_ref,
        observation_view_schema_version=admitted_view_schema_version,
        _observation_input_admitter=observation_input_admitter,
        observation_owner_input_required=policy.observation.requires_owner_input,
        _validation_marker=_AdmissionValidationToken(
            policy=policy,
            binding=binding,
            schema_version=SCHEMA_VERSION,
            admitted=admitted,
            policy_id=policy.policy_id,
            diagnostics=tuple(diagnostics),
            checkpoint=admitted_checkpoint,
            observation_view_ref=admitted_view_ref,
            observation_view_schema_version=admitted_view_schema_version,
            observation_input_admitter=observation_input_admitter,
            observation_owner_input_required=policy.observation.requires_owner_input,
        ),
    )


def validate_policy_action(
    policy: PolicyDescriptor,
    values: Sequence[float],
    *,
    bounds: Sequence[tuple[float, float]],
    timing: str,
) -> tuple[str, ...]:
    """Check a pilot action before invoking its existing owner projection."""
    errors: list[str] = []
    if timing != policy.action.timing:
        errors.append("policy.action_timing_mismatch:action.timing")
    if len(values) != policy.action.dimension or len(bounds) != policy.action.dimension:
        return tuple(errors + ["policy.action_dimension_mismatch:action.values"])
    _validate_action_bounds(bounds)
    for index, (value, (low, high)) in enumerate(zip(values, bounds)):
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or not low <= value <= high
        ):
            errors.append(f"policy.action_out_of_bounds:action.values[{index}]")
    return tuple(errors)


def select_policy(
    policies: Mapping[str, PolicyDescriptor],
    *,
    policy_ref: str,
) -> PolicyDescriptor:
    """Resolve a Policy by stable identity; compatibility is checked by admission."""
    key = str(policy_ref).strip()
    if not key:
        raise ValueError("policy.selection_missing")
    try:
        return policies[key]
    except KeyError as exc:
        raise ValueError("policy.selection_missing") from exc


def project_policy_observation(
    policy: PolicyDescriptor,
    admission: PolicyAdmission,
    values: Any,
    *,
    optional_defaults: Mapping[str, Any],
) -> tuple[tuple[Any, ...], tuple[str, ...]]:
    """Preserve declared field order and explicitly identify default provenance."""
    projected, sources, _owner = _prepare_policy_observation(
        policy, admission, values, optional_defaults=optional_defaults
    )
    return projected, sources


def _prepare_policy_observation(
    policy: PolicyDescriptor,
    admission: PolicyAdmission,
    observation: Any,
    *,
    optional_defaults: Mapping[str, Any],
    check_source_context: Callable[[], None] | None = None,
) -> tuple[tuple[Any, ...], tuple[str, ...], OwnerObservationProjection | None]:
    """Perform selected owner projection and the single numeric field check."""
    validate_policy_admission(policy, admission)

    def check_context() -> None:
        if check_source_context is not None:
            check_source_context()

    owner_input = None
    if policy.observation.requires_owner_input:
        admit_input = admission._observation_input_admitter
        if admit_input is None:
            raise ValueError("policy.observation_owner_input_missing")
        check_context()
        owner_input = admit_input(observation)
        check_context()
        if (
            type(owner_input) is not OwnerObservationProjection
            or not isinstance(owner_input.values, Mapping)
            or not isinstance(owner_input.source_facts, Mapping)
            or not callable(owner_input.require_current)
        ):
            raise TypeError("policy.observation_owner_input_invalid")
        owner_input.require_current()
        check_context()
        values = owner_input.values
    else:
        values = observation
        if not isinstance(values, Mapping):
            raise TypeError("policy runtime observation must be a field mapping")

    def checked(value: Any, shape: tuple[int, ...], name: str) -> Any:
        if not shape:
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
            ):
                raise ValueError(f"policy.field_value_invalid:{name}")
            return value
        if not isinstance(value, (list, tuple)) or len(value) != shape[0]:
            raise ValueError(f"policy.field_shape_mismatch:{name}")
        return tuple(checked(child, shape[1:], name) for child in value)

    projected: list[Any] = []
    provenance: list[str] = []
    required_names = {field.name for field in policy.observation.required}
    for field in policy.observation.required + policy.observation.optional:
        if field.name in values:
            value = values[field.name]
            provenance.append(f"{field.source_layer}:{field.name}")
        elif field.name not in required_names and field.name in optional_defaults:
            value = optional_defaults[field.name]
            provenance.append(f"explicit_default:{field.name}")
        else:
            raise ValueError(f"policy.field_value_missing:{field.name}")
        projected.append(checked(value, field.shape, field.name))
    if owner_input is not None:
        check_context()
        owner_input.require_current()
        check_context()
    return tuple(projected), tuple(provenance), owner_input


__all__ = [
    "ActionContract",
    "AgentBinding",
    "FieldSpec",
    "ObservationContract",
    "OwnerObservationProjection",
    "Policy",
    "PolicyAdmission",
    "PolicyCheckpoint",
    "PolicyCheckpointLoadError",
    "PolicyDescriptor",
    "PolicyRuntimeBinding",
    "SCHEMA_VERSION",
    "CHECKPOINT_SCHEMA_VERSION",
    "admit_policy",
    "load_policy_checkpoint",
    "select_policy",
    "validate_policy_action",
    "validate_policy_admission",
    "project_policy_observation",
]
