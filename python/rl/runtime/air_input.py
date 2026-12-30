"""Selected Air callback input evidence, not action admission or World replay.

These same-build values record the existing read_input boundary. They retain no
callback, grants, raw extra observation fields or arbitrary host context. Replay
is another read_input callable; the maintained Policy/native gates still run.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

import numpy as np

from .air_policy import AIR_EXECUTION_FIELDS, _air_action_values


_CONTEXT_FIELDS = (
    "agent_id", "policy_id", "policy_version", "domain", "role_id", "authority_scope",
    "communication_state", "episode_seed", "reset_index", "replay_identity",
    "clock_s", "dt_s", "observation_version",
)
_SCALARS = (type(None), bool, int, float, str)


@dataclass(frozen=True, slots=True)
class AirExecutionInputReceipt:
    """One input-returned sample; even rejected action candidates are evidence.

    Source id is an explicit host label, not authenticated identity. Observation
    bytes are the admitted ordered float32 field projections, not World truth.
    Candidate values preserve scalar types/precision before action validation.
    """

    sequence: int
    source_id: str
    context_facts: tuple[tuple[str, object], ...]
    observation_fields: tuple[tuple[str, bytes], ...]
    dt_s: float
    values: tuple[object, ...]


def _source_id(value):
    if type(value) is not str or not value.strip():
        raise ValueError("air.input.source_identity_required")
    return value


def _request(observation, context, dt):
    facts = tuple((name, context[name]) for name in _CONTEXT_FIELDS)
    if any(type(value) not in _SCALARS for _, value in facts):
        raise TypeError("air.input.context_scalar_closure_required")
    if type(dt) not in (int, float) or not isfinite(dt) or dt < 0 or context["dt_s"] != dt:
        raise ValueError("air.input.scheduler_dt_required")
    fields = []
    if set(observation) != {field.name for field in AIR_EXECUTION_FIELDS}:
        raise ValueError("air.input.admitted_observation_fields_required")
    for field in AIR_EXECUTION_FIELDS:
        values = observation[field.name]
        if type(values) is not np.ndarray or values.dtype != np.dtype("float32") or values.shape != field.shape:
            raise TypeError("air.input.admitted_float32_projection_required")
        fields.append((field.name, values.tobytes()))
    return facts, tuple(fields), dt


def _values(action):
    values = _air_action_values(action)
    if type(values) not in (list, tuple) or any(type(value) not in _SCALARS for value in values):
        raise TypeError("air.input.candidate_scalar_sequence_required")
    return tuple(values)


class AirExecutionInputRecorder:
    """Host-owned read_input adapter with an immutable detached receipt history.

    A callback exception publishes no sample. A returned recordable candidate is
    recorded before the existing binding's validation/authorization/projection;
    those later stages may reject it. Agent reset never erases this audit history.
    The host serializes calls; recursive reads reject rather than reorder samples.
    """

    def __init__(self, *, source_id: str, read_input):
        if not callable(read_input):
            raise TypeError("air.input.callback_required")
        self._source_id = _source_id(source_id)
        self._read_input = read_input
        self._receipts = []
        self._active = False

    @property
    def receipts(self) -> tuple[AirExecutionInputReceipt, ...]:
        return tuple(self._receipts)

    def __call__(self, observation, context, dt):
        if self._active:
            raise RuntimeError("air.input.read_in_progress")
        facts, fields, elapsed = _request(observation, context, dt)
        self._active = True
        try:
            action = self._read_input(observation, context, dt)
            values = _values(action)
            self._receipts.append(AirExecutionInputReceipt(
                len(self._receipts) + 1, self._source_id, facts, fields, elapsed, values,
            ))
            return action
        finally:
            self._active = False


class AirExecutionInputReplay:
    """Strict independent cursor on selected input-returned evidence.

    Selection checks source label and closed same-build value storage, not trust
    or execution. Each read checks exact admitted projection, known scheduler /
    Policy facts and dt. Extra trusted host context is deliberately not archived
    or compared. Mismatch/exhaustion leaves the cursor unchanged, with no live
    fallback. Supplying a candidate advances it even if later admission rejects.
    A new cursor starts replay; agent reset alone does not rewind external input.
    """

    def __init__(self, receipts, *, source_id: str):
        selected = _source_id(source_id)
        samples = tuple(receipts)
        for index, sample in enumerate(samples, start=1):
            if (type(sample) is not AirExecutionInputReceipt or type(sample.sequence) is not int
                    or sample.sequence != index or type(sample.source_id) is not str or sample.source_id != selected
                    or type(sample.context_facts) is not tuple
                    or any(type(row) is not tuple or len(row) != 2 for row in sample.context_facts)
                    or any(type(name) is not str for name, _ in sample.context_facts)
                    or tuple(row[0] for row in sample.context_facts) != _CONTEXT_FIELDS
                    or any(type(value) not in _SCALARS for _, value in sample.context_facts)
                    or type(sample.observation_fields) is not tuple
                    or len(sample.observation_fields) != len(AIR_EXECUTION_FIELDS)
                    or type(sample.dt_s) not in (int, float) or not isfinite(sample.dt_s) or sample.dt_s < 0
                    or dict(sample.context_facts)["dt_s"] != sample.dt_s
                    or type(sample.values) is not tuple
                    or any(type(value) not in _SCALARS for value in sample.values)):
                raise ValueError("air.input.receipt_selection_invalid")
            for field, row in zip(AIR_EXECUTION_FIELDS, sample.observation_fields):
                if (type(row) is not tuple or len(row) != 2 or type(row[0]) is not str or row[0] != field.name
                        or type(row[1]) is not bytes or len(row[1]) != field.shape[0] * 4):
                    raise ValueError("air.input.receipt_observation_closure_invalid")
        self._receipts = samples
        self._cursor = 0

    @property
    def consumed(self) -> int:
        """Candidates supplied, not commands admitted or native steps executed."""
        return self._cursor

    def __call__(self, observation, context, dt):
        request = _request(observation, context, dt)
        if self._cursor == len(self._receipts):
            raise ValueError("air.input.replay_exhausted")
        sample = self._receipts[self._cursor]
        if (request != (sample.context_facts, sample.observation_fields, sample.dt_s)
                or any(type(actual) is not type(recorded)
                       for (_, actual), (_, recorded) in zip(request[0], sample.context_facts))):
            raise ValueError("air.input.replay_request_changed")
        self._cursor += 1
        return sample.values
