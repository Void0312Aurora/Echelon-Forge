"""Explicit-only native runtime-candidate specifications; see native_pilot_spec.py."""

from __future__ import annotations

from dataclasses import replace

import pytest

from external_native_candidate_fixtures import external_candidate_bindings  # noqa: F401
from test_runtime_candidate import AGENTS, OBSERVATION, _actions, _session
from python.experiment.runtime_candidate import (
    RuntimeCandidateError,
    RuntimeCandidateSession,
    RuntimeKernelCandidateBackend,
    runtime_config_digest,
)
from python.experiment.trace import manifest_from_payload


def test_runtime_session_consumes_real_native_kernel_sibling(external_candidate_bindings) -> None:
    ef_py, candidate_py = external_candidate_bindings
    assert not hasattr(ef_py, "RuntimeKernelCandidate")
    native = candidate_py.RuntimeKernelCandidate(0x52544B2D50595448, 901, True, 19)
    backend = RuntimeKernelCandidateBackend(native, AGENTS)
    session = _session(backend)
    session.step(_actions(), observation_provenance=OBSERVATION)
    parent = session.head()
    child = session.fork(
        session.baseline,
        parent,
        intervention={"agent_0": "commit"},
        label="native_commit",
        horizon=2,
    )
    assert session.head(child) == parent
    session.step_branch(
        child,
        {"agent_0": "commit", "agent_1": "hold"},
        observation_provenance=OBSERVATION,
    )
    assert session.head(child).step == parent.step + 1
    assert session.head(session.baseline) == parent
    assert native.shutdown()


@pytest.mark.parametrize("seed", [19, 83, 191])
def test_real_aircraft_session_checkpoint_restore_nested_fork_and_verified_replay(
    seed: int, external_candidate_bindings,
) -> None:
    ef_py, candidate_py = external_candidate_bindings
    native = candidate_py.RuntimeKernelCandidate(0x52544B2D5245504C, seed, True, seed)
    backend = RuntimeKernelCandidateBackend(native, AGENTS)
    try:
        spawn = ef_py.WorldSpawnRequest()
        spawn.type_name = "Aircraft"
        spawn.z = 3000.0
        spawn.vx = 150.0
        assert native.spawn_unit(spawn)
        session = RuntimeCandidateSession(
            session_id="aircraft_replay",
            backend_id="runtime_candidate",
            scenario_ref="scenario:single_aircraft",
            seed=seed,
            agent_ids=AGENTS,
            config_digest=runtime_config_digest({"altitude_m": 3000, "speed_mps": 150}),
            policy_ref="policy:default_native_step",
            backend=backend,
        )
        assert session.capabilities.can_snapshot_restore
        initial = session.head()
        with pytest.raises(RuntimeCandidateError, match="rejected"):
            session.checkpoint()
        assert session.head() == initial
        session.step(_actions(), observation_provenance=OBSERVATION)
        saved = session.checkpoint()
        for _ in range(3):
            session.step(_actions(), observation_provenance=OBSERVATION)
        parent_trace = session.trace(session.baseline)
        parent_head = session.head()
        assert saved.state_digest != parent_head.state_digest
        # Three replayed transitions followed by the independent continuation
        # below need a four-step budget.
        restored = session.restore(saved, intervention=_actions(), label="restored", horizon=4)
        for expected in parent_trace.transitions[1:]:
            actual = session.step_branch(restored, _actions(), observation_provenance=OBSERVATION)
            assert replace(actual, branch_digest=expected.branch_digest) == expected
        assert session.head(restored) == parent_head
        nested_saved = session.checkpoint(restored)
        session.step_branch(restored, _actions(), observation_provenance=OBSERVATION)
        exhausted_head = session.head(restored)
        with pytest.raises(RuntimeCandidateError, match="horizon is exhausted"):
            session.step_branch(restored, _actions(), observation_provenance=OBSERVATION)
        assert session.head(restored) == exhausted_head
        nested = session.fork(restored, nested_saved, intervention=_actions(), label="nested")
        sibling = session.restore(saved, intervention=_actions(), label="sibling")
        session.step_branch(nested, _actions(), observation_provenance=OBSERVATION)
        assert session.head(nested) == session.head(restored)
        assert session.head(sibling) == saved
        replayed = session.replay(session.baseline, saved, label="verified_replay")
        assert session.head(replayed) == parent_head
        assert session.head() == parent_head
        assert session.trace(session.baseline) == parent_trace
        assert manifest_from_payload(session.manifest().to_payload()) == session.manifest()
    finally:
        assert native.shutdown()
