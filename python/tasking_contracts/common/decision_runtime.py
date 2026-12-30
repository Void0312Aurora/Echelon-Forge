"""Dependency-terminal runtime for independent decision models.

The runtime owns only the common scheduling envelope: model lifecycle, clock
monotonicity, decision cadence, decision-output caching, provenance context,
and active-roster routing. Observation, action, intent, and report payloads stay
opaque and remain owned by domain adapters. This module deliberately does not
import RL, gym, NumPy, native bindings, or a simulation runtime.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, replace
from math import isfinite
from typing import Any, Mapping, Sequence
from weakref import ReferenceType, WeakValueDictionary, ref

from python.composition.declarations import ContentPin

from .decision_registry import Policy, PolicyRegistry
from ..policy import PolicyRuntimeBinding, validate_policy_admission


DECISION_RUNTIME_STATUS_READY = "ready"
DECISION_RUNTIME_STATUS_RUNNING = "running"
DECISION_RUNTIME_STATUS_TERMINATED = "terminated"
DECISION_RUNTIME_STATUS_CLOSED = "closed"
DECISION_RUNTIME_ACTION_DECIDED = "decided"
DECISION_RUNTIME_ACTION_HELD = "held"


def _finite_nonnegative(value: float, *, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite non-negative number") from exc
    if not isfinite(number) or number < 0.0:
        raise ValueError(f"{name} must be a finite non-negative number")
    return number


@dataclass(frozen=True)
class DecisionRuntimeAgentSpec:
    """Common scheduling envelope binding one Agent to a Policy identity."""

    agent_id: str
    policy_id: str
    domain: str
    role_id: str
    decision_period_s: float = 0.0
    communication_state: str = "available"
    authority_scope: str = "unspecified"
    active: bool = True

    def __post_init__(self) -> None:
        values = {
            "agent_id": self.agent_id,
            "policy_id": self.policy_id,
            "domain": self.domain,
            "role_id": self.role_id,
            "communication_state": self.communication_state,
            "authority_scope": self.authority_scope,
        }
        for name, value in values.items():
            if not str(value).strip():
                raise ValueError(f"decision runtime {name} must be non-empty")
        object.__setattr__(self, "agent_id", str(self.agent_id).strip())
        object.__setattr__(self, "policy_id", str(self.policy_id).strip())
        object.__setattr__(self, "domain", str(self.domain).strip().lower())
        object.__setattr__(self, "role_id", str(self.role_id).strip())
        object.__setattr__(self, "communication_state", str(self.communication_state).strip())
        object.__setattr__(self, "authority_scope", str(self.authority_scope).strip())
        object.__setattr__(
            self, "decision_period_s",
            _finite_nonnegative(self.decision_period_s, name="decision_period_s"),
        )



@dataclass(frozen=True)
class DecisionRuntimeReport:
    """Keep this poll's input separate from the decision producing its action.

    ``observation_version`` is the poll label even during a hold. The decision
    pair records the last actual decision, not input freshness or a grant.
    """

    agent_id: str
    policy_id: str
    domain: str
    role_id: str
    clock_s: float
    dt_s: float
    decision_index: int
    observation_version: str
    decision_clock_s: float
    decision_observation_version: str
    action_source: str
    communication_state: str
    runtime_status: str


@dataclass(frozen=True)
class DecisionRuntimeStep:
    """Opaque action plus the common runtime report for one roster member."""

    action: Any
    report: DecisionRuntimeReport


@dataclass(frozen=True)
class _DecisionRuntimeContinuationState:
    """Private scheduler facts; the selected domain owns the output/model codec."""

    spec: DecisionRuntimeAgentSpec
    episode_seed: int | None
    reset_index: int
    last_clock_s: float | None
    last_decision_clock_s: float | None
    last_decision_observation_version: str | None
    next_decision_s: float
    has_action: bool
    decision_index: int

    def validate(self) -> None:
        if (
            type(self.spec) is not DecisionRuntimeAgentSpec
            or type(self.reset_index) is not int or self.reset_index <= 0
            or type(self.decision_index) is not int or self.decision_index < 0
            or type(self.has_action) is not bool
            or (self.episode_seed is not None and type(self.episode_seed) is not int)
        ):
            raise ValueError("decision_runtime.continuation_state_invalid")
        clocks = (self.last_clock_s, self.last_decision_clock_s, self.next_decision_s)
        if any(
            value is not None and (type(value) not in (int, float) or not isfinite(value) or value < 0)
            for value in clocks
        ) or self.next_decision_s is None:
            raise ValueError("decision_runtime.continuation_clock_invalid")
        if self.has_action:
            if type(self.last_decision_observation_version) is not str:
                raise ValueError("decision_runtime.continuation_output_origin_mismatch")
            if (
                self.decision_index == 0 or self.last_clock_s is None
                or self.last_decision_clock_s is None
                or self.last_decision_clock_s > self.last_clock_s
                or self.next_decision_s != self.last_decision_clock_s + self.spec.decision_period_s
            ):
                raise ValueError("decision_runtime.continuation_output_clock_mismatch")
        elif self.last_decision_observation_version is not None:
            raise ValueError("decision_runtime.continuation_output_origin_mismatch")
        elif self.decision_index or self.last_decision_clock_s is not None or self.next_decision_s != 0:
            raise ValueError("decision_runtime.continuation_output_clock_mismatch")


class DecisionRuntimeMemberReferenceError(RuntimeError):
    """A roster's current-member expectation or lifecycle transition was refused."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, eq=False)
class DecisionRuntimeMemberRef:
    """In-process expectation issued by one live roster for one member.

    Detached spec/epoch labels alone do not validate membership. The inert
    token and weak owner links do not retain a roster, agent or model. This
    reference is not a grant, persisted public runtime ID, or concurrent lease.
    """

    agent_id: str
    reset_index: int
    _owner: ReferenceType[DecisionRuntimeRoster]
    _agent: ReferenceType[DecisionRuntimeAgent]
    _epoch: object

    def __reduce_ex__(self, protocol: int) -> Any:
        raise TypeError("decision runtime member reference is not transferable")


class DecisionRuntimeAgent:
    """Schedule one registered decision model without owning domain payloads."""

    # Non-owning alias evidence, like PolicyRuntimeBinding's known bindings;
    # this is neither subject identity nor a membership/admission registry.
    _known_agents: WeakValueDictionary[int, DecisionRuntimeAgent] = WeakValueDictionary()

    def __init__(self, spec: DecisionRuntimeAgentSpec, model: Policy) -> None:
        if not isinstance(spec, DecisionRuntimeAgentSpec):
            raise TypeError("decision runtime agent requires DecisionRuntimeAgentSpec")
        if not isinstance(model, Policy):
            raise TypeError("decision runtime agent model must implement reset/decide/close")
        if isinstance(model, PolicyRuntimeBinding):
            model.validate_agent_binding(role_id=spec.role_id, authority_scope=spec.authority_scope)
            if spec.policy_id != model.policy.policy_id:
                raise ValueError("policy.runtime_assignment_policy_mismatch")
            period = model.policy.decision_period_s
            if period is not None and period != spec.decision_period_s:
                raise ValueError("policy.runtime_assignment_cadence_mismatch")
        self._spec = spec
        self._model = model
        self._has_admitted_binding = isinstance(model, PolicyRuntimeBinding)
        if self._has_admitted_binding:
            self._member_rosters: WeakValueDictionary[int, DecisionRuntimeRoster] = WeakValueDictionary()
            model._scheduler_owners[id(self)] = self
        self._member_step_depth = 0
        self._member_reset_epoch: object | None = None
        self._member_reset_active = False
        self.status = DECISION_RUNTIME_STATUS_READY
        self.episode_seed: int | None = None
        self.reset_index = 0
        self._last_clock_s: float | None = None
        self._last_decision_clock_s: float | None = None
        self._last_decision_observation_version: str | None = None
        self._next_decision_s: float = 0.0
        self._last_action: Any = None
        self._has_action = False
        self._decision_index = 0
        self._known_agents[id(self)] = self

    @property
    def spec(self) -> DecisionRuntimeAgentSpec:
        return self._spec

    @spec.setter
    def spec(self, value: DecisionRuntimeAgentSpec) -> None:
        if self._has_admitted_binding and value is not self._spec:
            raise AttributeError("policy.runtime_assignment_replacement_unsupported")
        self._spec = value

    @property
    def model(self) -> Policy:
        return self._model

    @model.setter
    def model(self, value: Policy) -> None:
        if self._has_admitted_binding and value is not self._model:
            raise AttributeError("policy.runtime_assignment_replacement_unsupported")
        self._model = value

    def __reduce_ex__(self, protocol: int) -> Any:
        if self._has_admitted_binding:
            # A copied scheduling envelope could duplicate live reset
            # evidence and cached outputs without a new owner reset.
            raise TypeError("decision_runtime.assignment_state_transfer_unsupported")
        return super().__reduce_ex__(protocol)

    def __setstate__(self, state) -> None:
        # Preserve the supported legacy copy/pickle behavior while keeping its
        # resulting known model aliases visible to concrete continuation owners.
        self.__dict__.update(state)
        # Never relabel a legacy unbound cache using a newer poll.
        self.__dict__.setdefault("_last_decision_observation_version", None)
        self._known_agents[id(self)] = self

    @property
    def replay_identity(self) -> str:
        seed = "none" if self.episode_seed is None else str(self.episode_seed)
        return f"{self.spec.agent_id}:{self.spec.policy_id}:seed={seed}:reset={self.reset_index}"

    @property
    def status(self) -> str:
        # Public status reflects the binding's actual lifecycle at this
        # synchronous query. There is no observer subscription.
        self._sync_binding_lifecycle()
        return self._status

    @status.setter
    def status(self, value: str) -> None:
        if self._has_admitted_binding and value == DECISION_RUNTIME_STATUS_RUNNING:
            # Compatibility assignment is not an owner reset. In particular,
            # it cannot revive a terminated or invalidated live assignment.
            self._sync_binding_lifecycle()
            return
        self._status = value
        if value != DECISION_RUNTIME_STATUS_RUNNING:
            self._member_reset_epoch = None
            if self._has_admitted_binding:
                self._last_action = None
                self._last_decision_observation_version = None
                self._has_action = False

    def _mark_binding_closed(self) -> None:
        """Invalidate only the scheduler cache of a terminal Policy binding."""
        self._status = DECISION_RUNTIME_STATUS_CLOSED
        self._member_reset_epoch = None
        self._last_action = None
        self._last_decision_observation_version = None
        self._has_action = False

    def _sync_closed_binding(self) -> bool:
        # A binding may have been closed through the owner API, outside this
        # wrapper. In particular, a held poll must observe that terminal state
        # even though it never calls the model. Other models retain their
        # existing lifecycle contract.
        if isinstance(self.model, PolicyRuntimeBinding) and self.model.closed:
            self._mark_binding_closed()
            return True
        return False

    def _sync_binding_lifecycle(self) -> bool:
        if self._sync_closed_binding():
            return True
        if (
            self._has_admitted_binding
            and self._status == DECISION_RUNTIME_STATUS_RUNNING
            and (
                self._member_reset_active
                or self._member_reset_epoch is None
                or self.model._current_reset_epoch() is not self._member_reset_epoch
            )
        ):
            # An out-of-band binding reset (even a failed one) has retired
            # this scheduler's assignment. The old output is not persistent
            # state; discard it and require a completed scheduler reset.
            self.status = DECISION_RUNTIME_STATUS_READY
        return False

    def _require_step_assignment(self, epoch: object | None) -> None:
        if not self._has_admitted_binding:
            return
        status = self.status
        if status == DECISION_RUNTIME_STATUS_CLOSED:
            raise RuntimeError(f"decision runtime agent is not running: {status}")
        if status != DECISION_RUNTIME_STATUS_RUNNING or self._member_reset_epoch is not epoch:
            raise RuntimeError("policy.runtime_assignment_changed")

    def _require_continuation_boundary(self) -> None:
        # No universal model/output serializer is implied by these private
        # scheduler seams. The concrete integration must select its own codec
        # and independently resolve current roster/resource ownership.
        fields = {
            "_spec", "_model", "_has_admitted_binding",
            "_member_step_depth", "_member_reset_epoch", "_member_reset_active",
            "_status", "episode_seed", "reset_index", "_last_clock_s",
            "_last_decision_clock_s", "_last_decision_observation_version",
            "_next_decision_s", "_last_action",
            "_has_action", "_decision_index",
        }
        if self._has_admitted_binding:
            fields.add("_member_rosters")
        if type(self) is not DecisionRuntimeAgent or set(vars(self)) != fields:
            raise TypeError("decision_runtime.continuation_owner_unsupported")
        if self._member_step_depth or self._member_reset_active:
            raise RuntimeError("decision_runtime.continuation_in_progress")
        if self._has_admitted_binding:
            self.model._require_continuation_boundary()

    def _capture_continuation_state(self) -> _DecisionRuntimeContinuationState:
        self._require_continuation_boundary()
        if self.status != DECISION_RUNTIME_STATUS_RUNNING:
            raise RuntimeError("decision_runtime.continuation_not_running")
        self._require_step_assignment(self._member_reset_epoch)
        state = _DecisionRuntimeContinuationState(
            self.spec, self.episode_seed, self.reset_index, self._last_clock_s,
            self._last_decision_clock_s, self._last_decision_observation_version, self._next_decision_s,
            self._has_action, self._decision_index,
        )
        state.validate()
        return state

    def _restore_continuation_state(
        self, state: _DecisionRuntimeContinuationState, *, action: Any,
    ) -> None:
        """Publish prepared domain state into a fresh concrete scheduler.

        Bound Policies independently admit resources and issue a fresh epoch;
        an unbound scripted model has neither an admission nor a grant to copy.
        The concrete integration owns model/output codecs in both cases.
        """
        self._require_continuation_boundary()
        if (
            self.status != DECISION_RUNTIME_STATUS_READY or self.reset_index != 0
            or (self._has_admitted_binding and (
                self._member_rosters or self.model._lifecycle_used
            ))
        ):
            raise RuntimeError("decision_runtime.continuation_requires_fresh_agent")
        if type(state) is not _DecisionRuntimeContinuationState or state.spec != self.spec:
            raise ValueError("decision_runtime.continuation_configuration_mismatch")
        state.validate()
        # Only this owner's capture issues these facts. The domain has already
        # reconstructed and validated its complete held output without sharing
        # mutable state or interpreting it as a fresh authorization.
        if state.has_action != (action is not None):
            raise ValueError("decision_runtime.continuation_output_mismatch")
        epoch = self.model._complete_continuation_restore() if self._has_admitted_binding else None
        self.episode_seed = state.episode_seed
        self.reset_index = state.reset_index
        self._last_clock_s = state.last_clock_s
        self._last_decision_clock_s = state.last_decision_clock_s
        self._last_decision_observation_version = state.last_decision_observation_version
        self._next_decision_s = state.next_decision_s
        self._has_action = state.has_action
        self._decision_index = state.decision_index
        self._last_action = action
        self._member_reset_epoch = epoch
        self._status = DECISION_RUNTIME_STATUS_RUNNING

    def reset(self, *, context: Any = None, episode_seed: int | None = None) -> None:
        if self.status == DECISION_RUNTIME_STATUS_CLOSED:
            raise RuntimeError("decision runtime agent is closed and cannot be reset")
        if not self._has_admitted_binding:
            self._reset_impl(context=context, episode_seed=episode_seed)
            self.status = DECISION_RUNTIME_STATUS_RUNNING
            return
        if self._member_reset_active:
            raise RuntimeError("policy.runtime_assignment_reset_in_progress")
        # No reference may be issued while a supported reset is staging.
        # In particular, a failed reset never re-certifies its earlier epoch.
        self._member_reset_active = True
        self.status = DECISION_RUNTIME_STATUS_READY
        try:
            self._reset_impl(context=context, episode_seed=episode_seed)
            epoch = self.model._current_reset_epoch()
            if epoch is None or self._status != DECISION_RUNTIME_STATUS_READY:
                raise RuntimeError("policy.runtime_assignment_changed")
            self._member_reset_epoch = epoch
            # Only a completed reset of this scheduler and its actual binding
            # can publish RUNNING for an admitted assignment.
            self._status = DECISION_RUNTIME_STATUS_RUNNING
        finally:
            self._member_reset_active = False

    def _reset_impl(self, *, context: Any, episode_seed: int | None) -> None:
        self.reset_index += 1
        self.episode_seed = None if episode_seed is None else int(episode_seed)
        self._last_clock_s = None
        self._last_decision_clock_s = None
        self._next_decision_s = 0.0
        self._last_action = None
        self._last_decision_observation_version = None
        self._has_action = False
        self._decision_index = 0
        base_context = dict(context) if isinstance(context, Mapping) else {}
        base_context.update(
            {
                "agent_id": self.spec.agent_id,
                "policy_id": self.spec.policy_id,
                "domain": self.spec.domain,
                "role_id": self.spec.role_id,
                "communication_state": self.spec.communication_state,
                "authority_scope": self.spec.authority_scope,
                "episode_seed": self.episode_seed,
                "reset_index": self.reset_index,
                "replay_identity": self.replay_identity,
            }
        )
        try:
            self.model.reset(context=base_context)
        finally:
            binding_closed = self._sync_closed_binding()
        if binding_closed:
            raise RuntimeError("decision runtime agent is closed and cannot be reset")

    def step(
        self,
        *,
        observation: Any,
        clock_s: float,
        observation_version: str = "",
        context: Any = None,
        force_decide: bool = False,
    ) -> DecisionRuntimeStep:
        if (self._has_admitted_binding and self._member_step_depth
                and self.status == DECISION_RUNTIME_STATUS_RUNNING):
            raise RuntimeError("policy.runtime_assignment_step_in_progress")
        self._member_step_depth += 1
        try:
            return self._step_impl(
                observation=observation, clock_s=clock_s,
                observation_version=observation_version, context=context,
                force_decide=force_decide,
            )
        finally:
            self._member_step_depth -= 1

    def _step_impl(
        self, *, observation: Any, clock_s: float, observation_version: str,
        context: Any, force_decide: bool,
    ) -> DecisionRuntimeStep:
        status = self.status
        if status == DECISION_RUNTIME_STATUS_READY:
            raise RuntimeError("decision runtime agent must be reset before stepping")
        if status != DECISION_RUNTIME_STATUS_RUNNING:
            raise RuntimeError(f"decision runtime agent is not running: {status}")
        step_epoch = self._member_reset_epoch
        now = _finite_nonnegative(clock_s, name="clock_s")
        # Caller conversions may synchronously invoke owner callbacks. Do
        # not write clocks into a replacement scheduler assignment.
        self._require_step_assignment(step_epoch)
        if self._last_clock_s is not None and now < self._last_clock_s:
            raise ValueError(
                f"decision runtime clock moved backwards for {self.spec.agent_id!r}: "
                f"{now} < {self._last_clock_s}"
            )
        dt = 0.0 if self._last_clock_s is None else now - self._last_clock_s
        self._last_clock_s = now
        observation_key = str(observation_version)
        self._require_step_assignment(step_epoch)

        due = (
            bool(force_decide)
            or not self._has_action
            or now >= self._next_decision_s
        )
        self._require_step_assignment(step_epoch)
        if due:
            decision_dt = (
                0.0
                if self._last_decision_clock_s is None
                else now - self._last_decision_clock_s
            )
            model_context = dict(context) if isinstance(context, Mapping) else {}
            model_context.update(
                {
                    "agent_id": self.spec.agent_id,
                    "policy_id": self.spec.policy_id,
                    "domain": self.spec.domain,
                    "role_id": self.spec.role_id,
                    "clock_s": now,
                    "dt_s": decision_dt,
                    "observation_version": observation_key,
                    "communication_state": self.spec.communication_state,
                    "authority_scope": self.spec.authority_scope,
                    "episode_seed": self.episode_seed,
                    "reset_index": self.reset_index,
                    "replay_identity": self.replay_identity,
                }
            )
            self._require_step_assignment(step_epoch)
            owner_entered = False

            def mark_owner_call() -> None:
                nonlocal owner_entered
                owner_entered = True

            try:
                if self._has_admitted_binding:
                    action = self.model._decide_for_assignment(
                        observation=observation,
                        context=model_context,
                        dt=decision_dt,
                        check_assignment=lambda: self._require_step_assignment(step_epoch),
                        on_owner_call=mark_owner_call,
                    )
                else:
                    action = self.model.decide(
                        observation=observation,
                        context=model_context,
                        dt=decision_dt,
                    )
            except BaseException:
                # An admitted owner may have advanced private model/input state
                # before validation or projection fails. No action was published,
                # but rollback is not known. Retire only the entry assignment;
                # never poison a separately completed callback-time reset.
                if (self._has_admitted_binding and owner_entered
                        and self._member_reset_epoch is step_epoch
                        and self._status == DECISION_RUNTIME_STATUS_RUNNING):
                    self.status = DECISION_RUNTIME_STATUS_READY
                raise
            finally:
                binding_closed = self._sync_binding_lifecycle()
            if binding_closed:
                raise RuntimeError(f"decision runtime agent is not running: {self.status}")
            self._require_step_assignment(step_epoch)
            self._last_action = action
            self._last_decision_clock_s = now
            self._last_decision_observation_version = observation_key
            self._has_action = True
            self._decision_index += 1
            self._next_decision_s = now + self.spec.decision_period_s
            source = DECISION_RUNTIME_ACTION_DECIDED
        else:
            # This is a decision-output cache hit. Action validity, expiry,
            # interpolation, and drop behavior belong to the maintained
            # facade ActionHoldPolicy.
            source = DECISION_RUNTIME_ACTION_HELD

        # Do not publish an output if synchronous request processing closed the
        # binding after the entry guard. This is not a concurrency guarantee.
        if self._sync_closed_binding():
            raise RuntimeError(f"decision runtime agent is not running: {self.status}")
        self._require_step_assignment(step_epoch)

        if self._last_decision_clock_s is None or self._last_decision_observation_version is None:
            raise RuntimeError("decision_runtime.held_output_origin_unavailable")
        report = DecisionRuntimeReport(
            agent_id=self.spec.agent_id,
            policy_id=self.spec.policy_id,
            domain=self.spec.domain,
            role_id=self.spec.role_id,
            clock_s=now,
            dt_s=dt,
            decision_index=self._decision_index,
            observation_version=observation_key,
            decision_clock_s=self._last_decision_clock_s,
            decision_observation_version=self._last_decision_observation_version,
            action_source=source,
            communication_state=self.spec.communication_state,
            runtime_status=self.status,
        )
        return DecisionRuntimeStep(action=self._last_action, report=report)

    def terminate(self, *, reason: str = "") -> None:
        if self.status == DECISION_RUNTIME_STATUS_CLOSED:
            return
        self.status = DECISION_RUNTIME_STATUS_TERMINATED
        self.termination_reason = str(reason)

    def close(self) -> None:
        if self.status == DECISION_RUNTIME_STATUS_CLOSED:
            return
        if isinstance(self.model, PolicyRuntimeBinding):
            # The binding's close is terminal even on owner failure. Reflect
            # that contract and remove cached output before its callback runs.
            self._mark_binding_closed()
            self.model.close()
            return
        self.model.close()
        self.status = DECISION_RUNTIME_STATUS_CLOSED


class DecisionRuntimeRoster:
    """Deterministic active-roster router for independent decision models."""

    _known_rosters: WeakValueDictionary[int, DecisionRuntimeRoster] = WeakValueDictionary()

    def __init__(self, agents: Sequence[DecisionRuntimeAgent] = ()) -> None:
        self._agents: dict[str, DecisionRuntimeAgent] = {}
        self._member_transition_active = False
        self._operation_depth = 0
        for agent in agents:
            self.add(agent)
        self._known_rosters[id(self)] = self

    @classmethod
    def from_registry(
        cls,
        registry: PolicyRegistry,
        specs: Sequence[DecisionRuntimeAgentSpec],
        *,
        factory_kwargs_by_agent: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> "DecisionRuntimeRoster":
        kwargs_by_agent = factory_kwargs_by_agent or {}
        agents = []
        for spec in specs:
            kwargs = dict(kwargs_by_agent.get(spec.agent_id, {}))
            model = registry.create_for(
                domain=spec.domain,
                role_id=spec.role_id,
                policy_id=spec.policy_id,
                **kwargs,
            )
            agents.append(DecisionRuntimeAgent(spec, model))
        return cls(agents)

    def add(self, agent: DecisionRuntimeAgent) -> None:
        self._require_idle_transition()
        self._add_member(agent)

    def _add_member(self, agent: DecisionRuntimeAgent) -> None:
        if not isinstance(agent, DecisionRuntimeAgent):
            raise TypeError("decision runtime roster entries must be DecisionRuntimeAgent")
        if agent.spec.agent_id in self._agents:
            raise ValueError(f"duplicate decision runtime agent: {agent.spec.agent_id}")
        self._agents[agent.spec.agent_id] = agent
        if agent._has_admitted_binding:
            agent._member_rosters[id(self)] = self

    def _require_idle_transition(self) -> None:
        if self._member_transition_active:
            raise DecisionRuntimeMemberReferenceError("decision_runtime.member_transition_in_progress")

    @contextmanager
    def _roster_operation(self):
        self._require_idle_transition()
        self._operation_depth += 1
        try:
            yield
        finally:
            self._operation_depth -= 1

    def independent_member(
        self,
        expected: DecisionRuntimeMemberRef,
        *,
        expected_checkpoint_descriptor_pin: ContentPin | None = None,
        expected_checkpoint_artifact_pin: ContentPin | None = None,
    ) -> DecisionRuntimeAgent:
        """Resolve an idle concrete member with no known shared runtime owner.

        Use the same currentness and optional resource checks as ``agent`` and
        the existing retirement ownership contract. This synchronous query
        neither changes the assignment nor grants a lease. A caller operating
        on the independently selected owner's state must serialize its calls
        and recheck the selection before publication.
        """
        self._require_idle_transition()
        if self._operation_depth:
            raise DecisionRuntimeMemberReferenceError("decision_runtime.member_transition_in_progress")
        if not isinstance(expected, DecisionRuntimeMemberRef):
            raise DecisionRuntimeMemberReferenceError("decision_runtime.member_reference_kind")
        if expected_checkpoint_descriptor_pin is None and expected_checkpoint_artifact_pin is None:
            source = self.agent(expected)
        else:
            source = self.agent(
                expected,
                expected_checkpoint_descriptor_pin=expected_checkpoint_descriptor_pin,
                expected_checkpoint_artifact_pin=expected_checkpoint_artifact_pin,
            )
        # Only the concrete maintained scheduler/binding implementations have
        # the supported independent owner and retirement semantics. A custom
        # wrapper may have different ownership or disposal semantics.
        if (
            type(self) is not DecisionRuntimeRoster
            or type(source) is not DecisionRuntimeAgent
            or type(source.model) is not PolicyRuntimeBinding
        ):
            raise DecisionRuntimeMemberReferenceError("decision_runtime.member_transition_unsupported")
        if source._member_step_depth or source._member_reset_active or source.model._decision_depth:
            raise DecisionRuntimeMemberReferenceError("decision_runtime.member_transition_in_progress")
        if (
            len(source._member_rosters) != 1
            or source._member_rosters.get(id(self)) is not self
            or len(source.model._scheduler_owners) != 1
            or source.model._scheduler_owners.get(id(source)) is not source
            or source.model._has_known_model_alias()
            or self._shares_policy_owner(source)
        ):
            raise DecisionRuntimeMemberReferenceError("decision_runtime.member_transition_shared_owner")
        return source

    def _shares_policy_owner(
        self, agent: DecisionRuntimeAgent, *, ignore: DecisionRuntimeAgent | None = None,
    ) -> bool:
        binding = agent._model
        for member in self._agents.values():
            if member is agent or member is ignore:
                continue
            model = member._model
            if (
                model is binding
                or model is binding._model
                or (isinstance(model, PolicyRuntimeBinding) and model._model is binding._model)
            ):
                return True
        return False

    def _require_independent_continuation_members(self, expected_ids: Sequence[str]) -> None:
        """Private continuation preflight; concrete integrations own model codecs.

        Only known maintained scheduler/roster/Policy aliases are discoverable;
        this is not a proof against arbitrary external Python references.
        """
        if set(vars(self)) != {"_agents", "_member_transition_active", "_operation_depth"}:
            raise TypeError("decision_runtime.continuation_roster_state_unsupported")
        self._require_idle_transition()
        if self._operation_depth:
            raise RuntimeError("decision_runtime.continuation_in_progress")
        if set(self._agents) != set(expected_ids):
            raise TypeError("decision_runtime.continuation_roster_population_unsupported")
        if len({id(agent.model) for agent in self._agents.values()}) != len(self._agents):
            raise TypeError("decision_runtime.continuation_shared_model_unsupported")
        for agent in self._agents.values():
            if agent._has_admitted_binding:
                self.independent_member(self.capture_member(agent.spec.agent_id))
                if any(other is not agent and other.model is agent.model.model
                       for other in tuple(DecisionRuntimeAgent._known_agents.values())):
                    raise TypeError("decision_runtime.continuation_shared_model_unsupported")
                continue
            if any(other is not agent and other.model is agent.model
                   for other in tuple(DecisionRuntimeAgent._known_agents.values())):
                raise TypeError("decision_runtime.scripted_continuation_shared_model_unsupported")
            if any(other is not self and any(member is agent for member in other._agents.values())
                   for other in tuple(self._known_rosters.values())):
                raise TypeError("decision_runtime.scripted_continuation_shared_member_unsupported")
            if any(binding.model is agent.model
                   for binding in tuple(PolicyRuntimeBinding._known_bindings.values())):
                raise TypeError("decision_runtime.scripted_continuation_shared_binding_unsupported")

    def _validate_replacement(
        self, source: DecisionRuntimeAgent, destination: DecisionRuntimeAgent,
    ) -> None:
        if (
            type(destination) is not DecisionRuntimeAgent
            or type(destination.model) is not PolicyRuntimeBinding
        ):
            raise DecisionRuntimeMemberReferenceError("decision_runtime.member_replacement_unsupported")
        if (
            destination is source or destination.model is source.model
            or destination.model.model is source.model.model
            or destination._member_rosters
            or len(destination.model._scheduler_owners) != 1
            or destination.model._scheduler_owners.get(id(destination)) is not destination
            or destination.model._has_known_model_alias()
            or self._shares_policy_owner(destination, ignore=source)
        ):
            raise DecisionRuntimeMemberReferenceError("decision_runtime.member_replacement_shared_owner")
        if (
            destination.status != DECISION_RUNTIME_STATUS_READY
            or destination.reset_index != 0
            or destination._member_reset_active
            or destination._member_step_depth
            or destination.model._lifecycle_used
        ):
            raise DecisionRuntimeMemberReferenceError("decision_runtime.member_replacement_not_fresh")
        # Keep routing, view, endpoints and grants exactly compatible; the
        # independently admitted replacement may select a different Policy
        # identity/version/content without inheriting the old model or cache.
        source_binding = source.model
        destination_binding = destination.model
        source_grant = validate_policy_admission(source_binding.policy, source_binding.admission)
        destination_grant = validate_policy_admission(
            destination_binding.policy, destination_binding.admission,
        )
        if (
            replace(destination.spec, policy_id=source.spec.policy_id) != source.spec
            or destination.spec.policy_id != destination_binding.policy.policy_id
            or destination_binding.policy.observation != source_binding.policy.observation
            or destination_binding.policy.action != source_binding.policy.action
            or destination_binding.bounds != source_binding.bounds
            or destination_binding.timing != source_binding.timing
            or destination_grant != source_grant
        ):
            raise DecisionRuntimeMemberReferenceError("decision_runtime.member_replacement_incompatible")

    def _retire_source(self, source: DecisionRuntimeAgent) -> None:
        # Remove the actual member before the existing terminal close path
        # enters owner code. Failure leaves the slot vacant, never live-old
        # or partly published-new, and is intentionally observable to caller.
        del self._agents[source.spec.agent_id]
        source._member_rosters.pop(id(self), None)
        source.close()

    def retire_member(self, expected: DecisionRuntimeMemberRef) -> None:
        """Explicitly retire one current concrete admitted member and free its slot."""
        source = self.independent_member(expected)
        self._member_transition_active = True
        try:
            self._retire_source(source)
        finally:
            self._member_transition_active = False

    def replace_member(
        self, expected: DecisionRuntimeMemberRef, replacement: DecisionRuntimeAgent,
    ) -> None:
        """Retire a member and install an independent compatible READY scheduler.

        This is a fresh assignment, not continuation of model, clocks, cache
        or reset epoch. The caller must explicitly reset the new assignment.
        No rollback of an already-entered owner close callback is promised.
        """
        source = self.independent_member(expected)
        self._validate_replacement(source, replacement)
        self._member_transition_active = True
        try:
            self._retire_source(source)
            # Owner close code may touch the independently supplied target;
            # do not publish it if that invalidated its preflight.
            self._validate_replacement(source, replacement)
            self._add_member(replacement)
        finally:
            self._member_transition_active = False

    def _live_member_epoch(self, agent: DecisionRuntimeAgent) -> object:
        # Only the actual admitted Policy binding supplies enough identity
        # and owner lifecycle evidence for this supported reference scope.
        if not agent._has_admitted_binding or not isinstance(agent.model, PolicyRuntimeBinding):
            raise DecisionRuntimeMemberReferenceError("decision_runtime.member_binding_unsupported")
        if (
            agent.spec.policy_id != agent.model.policy.policy_id
            or agent.spec.authority_scope == "unspecified"
        ):
            raise DecisionRuntimeMemberReferenceError("decision_runtime.member_scope_mismatch")
        if (
            agent.spec.active is not True
            or agent.status != DECISION_RUNTIME_STATUS_RUNNING
            or agent._member_reset_active
            or agent._member_reset_epoch is None
            or agent.model._current_reset_epoch() is not agent._member_reset_epoch
        ):
            raise DecisionRuntimeMemberReferenceError("decision_runtime.member_not_live")
        try:
            agent.model.validate_agent_binding(
                role_id=agent.spec.role_id, authority_scope=agent.spec.authority_scope
            )
        except (TypeError, ValueError, RuntimeError) as exc:
            raise DecisionRuntimeMemberReferenceError(
                "decision_runtime.member_scope_mismatch"
            ) from exc
        return agent._member_reset_epoch

    def capture_member(self, agent_id: str) -> DecisionRuntimeMemberRef:
        """Issue a scoped expectation at a stable supported owner boundary."""
        if not isinstance(agent_id, str):
            raise DecisionRuntimeMemberReferenceError("decision_runtime.member_reference_kind")
        agent = self.agent(agent_id)
        epoch = self._live_member_epoch(agent)
        if self._agents.get(agent.spec.agent_id) is not agent:
            raise DecisionRuntimeMemberReferenceError("decision_runtime.member_scope_mismatch")
        return DecisionRuntimeMemberRef(
            agent_id=agent.spec.agent_id,
            reset_index=agent.reset_index,
            _owner=ref(self),
            _agent=ref(agent),
            _epoch=epoch,
        )

    def agent(
        self,
        agent_id: str | DecisionRuntimeMemberRef,
        *,
        expected_checkpoint_descriptor_pin: ContentPin | None = None,
        expected_checkpoint_artifact_pin: ContentPin | None = None,
    ) -> DecisionRuntimeAgent:
        """Resolve a current member and, when supplied, its exact resource selection.

        Both independent checkpoint pins are required together and only with
        an issued member reference. This point-in-time check uses the existing
        binding and does not reload a resource, grant access, transfer state,
        or extend validity beyond the lookup.
        """
        resource_expected = (
            expected_checkpoint_descriptor_pin is not None
            or expected_checkpoint_artifact_pin is not None
        )
        if resource_expected:
            if not isinstance(agent_id, DecisionRuntimeMemberRef):
                raise DecisionRuntimeMemberReferenceError(
                    "decision_runtime.member_resource_reference_required"
                )
            if not (
                type(expected_checkpoint_descriptor_pin) is ContentPin
                and type(expected_checkpoint_artifact_pin) is ContentPin
            ):
                raise DecisionRuntimeMemberReferenceError(
                    "decision_runtime.member_resource_expectation_invalid"
                )
        if isinstance(agent_id, DecisionRuntimeMemberRef):
            expected = agent_id
            if (
                not isinstance(expected._owner, ReferenceType)
                or not isinstance(expected._agent, ReferenceType)
                or type(expected.agent_id) is not str
                or type(expected.reset_index) is not int
                or expected.reset_index <= 0
            ):
                raise DecisionRuntimeMemberReferenceError("decision_runtime.member_reference_kind")
            if expected._owner() is not self:
                raise DecisionRuntimeMemberReferenceError("decision_runtime.member_owner_mismatch")
            agent = self._agents.get(expected.agent_id)
            if agent is None or agent is not expected._agent():
                raise DecisionRuntimeMemberReferenceError("decision_runtime.member_stale")
            if (
                self._live_member_epoch(agent) is not expected._epoch
                or agent.reset_index != expected.reset_index
                or agent.spec.agent_id != expected.agent_id
            ):
                raise DecisionRuntimeMemberReferenceError("decision_runtime.member_stale")
            if resource_expected:
                # _live_member_epoch has required and validated the actual
                # PolicyRuntimeBinding, not a detached/reconstructed receipt.
                pins = agent.model._admitted_checkpoint_resource_pins()
                if pins is None:
                    raise DecisionRuntimeMemberReferenceError(
                        "decision_runtime.member_resource_unsupported"
                    )
                if pins[0] != expected_checkpoint_descriptor_pin:
                    raise DecisionRuntimeMemberReferenceError(
                        "decision_runtime.member_resource_descriptor_pin_mismatch"
                    )
                if pins[1] != expected_checkpoint_artifact_pin:
                    raise DecisionRuntimeMemberReferenceError(
                        "decision_runtime.member_resource_artifact_pin_mismatch"
                    )
            return agent
        try:
            return self._agents[str(agent_id)]
        except KeyError as exc:
            raise KeyError(f"unknown decision runtime agent: {agent_id}") from exc

    def reset(
        self,
        *,
        context_by_agent: Mapping[str, Any] | None = None,
        episode_seed: int | None = None,
    ) -> None:
        with self._roster_operation():
            contexts = context_by_agent or {}
            for agent_id in sorted(self._agents):
                self._agents[agent_id].reset(
                    context=contexts.get(agent_id),
                    episode_seed=episode_seed,
                )

    def step(
        self,
        *,
        observations: Mapping[str, Any],
        clock_s: float,
        observation_versions: Mapping[str, str] | None = None,
        context_by_agent: Mapping[str, Any] | None = None,
        force_decide: bool = False,
    ) -> dict[str, DecisionRuntimeStep]:
        with self._roster_operation():
            versions = observation_versions or {}
            contexts = context_by_agent or {}
            active_ids = tuple(
                agent_id
                for agent_id in sorted(self._agents)
                if self._agents[agent_id].spec.active
            )
            for agent_id in active_ids:
                if agent_id not in observations:
                    raise KeyError(f"missing observation for active decision runtime agent: {agent_id}")

            results: dict[str, DecisionRuntimeStep] = {}
            for agent_id in active_ids:
                agent = self._agents[agent_id]
                results[agent_id] = agent.step(
                    observation=observations[agent_id],
                    clock_s=clock_s,
                    observation_version=versions.get(agent_id, ""),
                    context=contexts.get(agent_id),
                    force_decide=force_decide,
                )
            return results

    def terminate(self, *, reason: str = "") -> None:
        with self._roster_operation():
            for agent_id in sorted(self._agents):
                self._agents[agent_id].terminate(reason=reason)

    def close(self) -> None:
        with self._roster_operation():
            for agent_id in sorted(self._agents):
                self._agents[agent_id].close()

    def __reduce_ex__(self, protocol: int) -> Any:
        if self._member_transition_active or any(agent._has_admitted_binding for agent in self._agents.values()):
            raise TypeError("decision_runtime.assignment_state_transfer_unsupported")
        return super().__reduce_ex__(protocol)

    def __setstate__(self, state) -> None:
        self.__dict__.update(state)
        self._known_rosters[id(self)] = self

    def snapshot(self) -> tuple[DecisionRuntimeAgentSpec, ...]:
        """Return static roster specifications, not live scheduler/model state."""
        return tuple(self._agents[agent_id].spec for agent_id in sorted(self._agents))


__all__ = [
    "DECISION_RUNTIME_ACTION_DECIDED",
    "DECISION_RUNTIME_ACTION_HELD",
    "DECISION_RUNTIME_STATUS_CLOSED",
    "DECISION_RUNTIME_STATUS_READY",
    "DECISION_RUNTIME_STATUS_RUNNING",
    "DECISION_RUNTIME_STATUS_TERMINATED",
    "DecisionRuntimeAgent",
    "DecisionRuntimeAgentSpec",
    "DecisionRuntimeMemberRef",
    "DecisionRuntimeMemberReferenceError",
    "DecisionRuntimeReport",
    "DecisionRuntimeRoster",
    "DecisionRuntimeStep",
]
