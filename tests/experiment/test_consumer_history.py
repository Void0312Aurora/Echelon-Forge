"""Actual reference trace owner selected history traversal through the local Host."""
from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport
from echelon_forge_sdk.composition.byte_facts import raw_sha256
from echelon_forge_sdk.contracts.consumer_evidence import RecordedTraceSelection
from echelon_forge_sdk.contracts.consumer_history import (
    TRACE_HISTORY_SERVICE,
    RecordedComparisonCursor,
    RecordedHistoryError,
    RecordedHistoryErrorCode,
    RecordedHistoryKind,
    RecordedSnapshotReferenceRow,
    RecordedStepSpan,
    RecordedTransitionReferenceRow,
    compare_recorded_snapshot_references,
)
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason, SelectedReadService
from python.experiment.consumer_history import RecordedTraceHistoryConsumerService
from python.experiment.contracts import FIXED_PROTOCOL_PROVENANCE, canonical_bytes
from python.experiment.reference_session import DelayedCommitmentWorld, ReferenceSession
from python.simulation.consumer_host import EmbeddedReadHost

SNAPSHOTS = RecordedHistoryKind.SNAPSHOT_REFERENCES
TRANSITIONS = RecordedHistoryKind.TRANSITION_RECORDS


def _step(session, branch, action="hold"):
    session.step(branch, {"observer": action}, observation_provenance=FIXED_PROTOCOL_PROVENANCE)


def _source(directory: Path, *, evidence_label="toy"):
    # The maintained owner supplies actual reference histories. No native
    # World setup, state, execution receipt, or combat-specific material.
    session = ReferenceSession.open(
        session_id="recorded_reference", seed=23, agent_ids=("observer",), policy_ref="reference:hold",
        world=DelayedCommitmentWorld(max_steps=5, evidence_label=evidence_label),
    )
    early = session.fork(session.baseline, session.head(session.baseline), intervention={"observer": "hold"}, label="early")
    _step(session, session.baseline)
    divergent = session.fork(session.baseline, session.head(session.baseline), intervention={"observer": "commit"}, label="branch")
    _step(session, divergent, "commit")
    _step(session, divergent)
    for _ in range(3):
        _step(session, session.baseline)
    late = session.fork(session.baseline, session.head(session.baseline), intervention={"observer": "hold"}, label="late")
    _step(session, session.baseline)
    manifest = session.manifest()
    raw = canonical_bytes(manifest.to_payload())
    path = directory / "manifest.json"
    path.write_bytes(raw)
    selection = RecordedTraceSelection("reference/manifest", raw_sha256(raw), manifest.digest, session.baseline.digest)
    return session, manifest, selection, path, divergent, early, late


def _service(selection, path, contract=TRACE_HISTORY_SERVICE):
    return RecordedTraceHistoryConsumerService(selection, manifest_path=path, contract=contract)


def _read_branch(selection, path, branch):
    return _service(replace(selection, branch_digest=branch.digest), path).read()


def _local_error(code, call):
    with pytest.raises(RecordedHistoryError) as exc:
        call()
    assert exc.value.code is code


def _owner_refused(service, reason=ConsumerRefusalReason.OWNER_REFUSED):
    with pytest.raises(ConsumerRefusal) as exc:
        service.read()
    assert exc.value.reason is reason
    return exc.value.diagnostic


def test_actual_owner_history_typed_pages_reuse_transition_and_snapshot_reference_identities(tmp_path):
    session, manifest, selection, path, _, _, _ = _source(tmp_path)
    provider = _service(selection, path)
    assert isinstance(provider, SelectedReadService)
    detached = provider.read()
    assert detached.selection == selection
    assert detached.evidence_label == "toy"
    assert detached.session_digest == session.spec.digest and detached.policy_ref == manifest.policy_ref
    assert detached.branch_label == session.baseline.label and detached.parent_branch_digest is None and detached.branch_depth == 0
    assert detached.span(TRANSITIONS) == RecordedStepSpan(0, 5)
    assert detached.span(SNAPSHOTS) == RecordedStepSpan(0, 6)
    expected = session.trace(session.baseline).transitions

    page = detached.page(TRANSITIONS, limit=2)
    assert page.span == RecordedStepSpan(0, 5) and page.start_step == 0
    assert all(type(row) is RecordedTransitionReferenceRow for row in page.rows)
    assert tuple(row.transition_digest for row in page.rows) == tuple(item.digest for item in expected[:2])
    assert page.selection == page.next_cursor.selection == selection
    assert page.next_cursor.next_step == 2
    second = detached.page(TRANSITIONS, limit=2, cursor=page.next_cursor)
    third = detached.page(TRANSITIONS, limit=2, cursor=second.next_cursor)
    assert third.next_cursor is None and third.rows[0].declared_terminated is expected[-1].terminated is True
    all_rows = page.rows + second.rows + third.rows
    assert tuple(row.step for row in all_rows) == tuple(item.step for item in expected)
    assert tuple(row.source_snapshot_digest for row in all_rows) == tuple(item.source_snapshot_digest for item in expected)
    assert tuple(row.target_snapshot_digest for row in all_rows) == tuple(item.target_snapshot_digest for item in expected)
    assert tuple(row.observation_provenance for row in all_rows) == tuple(item.observation_provenance for item in expected)

    snapshots = detached.page(SNAPSHOTS, limit=20)
    assert all(type(row) is RecordedSnapshotReferenceRow for row in snapshots.rows)
    assert tuple(row.snapshot_digest for row in snapshots.rows) == (
        session.baseline.origin_snapshot_digest, *(item.target_snapshot_digest for item in expected),
    )
    assert snapshots.rows[-1].snapshot_digest == session.head(session.baseline).digest
    assert not hasattr(detached, "state") and not hasattr(detached, "restore")
    assert not hasattr(page.rows[0], "actions") and not hasattr(page.rows[0], "rewards")
    with pytest.raises(FrozenInstanceError):
        page.rows[0].step = 10
    with pytest.raises(FrozenInstanceError):
        detached.transitions = ()
    with pytest.raises(TypeError):
        replace(page, rows=list(page.rows))
    provider.close()
    assert detached.page(TRANSITIONS, limit=1).rows == page.rows[:1]
    _owner_refused(provider, ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)


def test_branch_nonzero_origin_empty_retention_and_exact_seek(tmp_path):
    session, _, selection, path, divergent, early, _ = _source(tmp_path)
    history = _read_branch(selection, path, divergent)
    assert history.origin_step == 1
    assert history.parent_branch_digest == session.baseline.digest and history.branch_label == divergent.label
    assert history.branch_depth == divergent.depth == 1
    assert history.span(TRANSITIONS) == RecordedStepSpan(1, 3)
    assert history.span(SNAPSHOTS) == RecordedStepSpan(1, 4)
    # Origin before first transition and final snapshot are actual distinct
    # records; step 0 is outside this selected branch, not a zero observation.
    last = history.page(SNAPSHOTS, cursor=history.cursor_at(SNAPSHOTS, 3), limit=1)
    assert last.rows[0].snapshot_digest == session.head(divergent).digest
    assert last.next_cursor is None
    exhausted = history.page(SNAPSHOTS, cursor=history.cursor_at(SNAPSHOTS, 4), limit=1)
    assert exhausted.rows == () and exhausted.next_cursor is None
    _local_error(RecordedHistoryErrorCode.OUTSIDE_RECORDED_RANGE, lambda: history.cursor_at(SNAPSHOTS, 0))
    _local_error(RecordedHistoryErrorCode.OUTSIDE_RECORDED_RANGE, lambda: history.cursor_at(SNAPSHOTS, 5))

    empty = _read_branch(selection, path, early)
    assert empty.span(TRANSITIONS) == RecordedStepSpan(0, 0)
    assert empty.page(TRANSITIONS, limit=1).rows == ()
    assert empty.span(SNAPSHOTS) == RecordedStepSpan(0, 1)
    assert empty.page(SNAPSHOTS, limit=1).rows == (RecordedSnapshotReferenceRow(0, early.origin_snapshot_digest),)


@pytest.mark.parametrize("bad", [0, -1, True, 1.0])
def test_invalid_page_limit_refuses_without_clipping(tmp_path, bad):
    _, _, selection, path, _, _, _ = _source(tmp_path)
    history = _service(selection, path).read()
    _local_error(RecordedHistoryErrorCode.INVALID_QUERY, lambda: history.page(SNAPSHOTS, limit=bad))


def test_exact_source_branch_and_view_cursor_no_fallback(tmp_path):
    _, _, selection, path, divergent, _, _ = _source(tmp_path)
    root = _service(selection, path).read()
    child = _read_branch(selection, path, divergent)
    root_cursor = root.page(SNAPSHOTS, limit=1).next_cursor
    _local_error(RecordedHistoryErrorCode.WRONG_CURSOR_SCOPE, lambda: root.page(TRANSITIONS, limit=1, cursor=root_cursor))
    _local_error(RecordedHistoryErrorCode.WRONG_CURSOR_SCOPE, lambda: child.page(SNAPSHOTS, limit=1, cursor=root_cursor))
    for name in ("source_ref", "manifest_sha256", "manifest_digest", "branch_digest"):
        changed = replace(selection, **{name: "a different source" if name == "source_ref" else "0" * 64})
        other = replace(root_cursor, selection=changed)
        _local_error(RecordedHistoryErrorCode.WRONG_CURSOR_SCOPE, lambda: root.page(SNAPSHOTS, limit=1, cursor=other))
    _local_error(RecordedHistoryErrorCode.INVALID_QUERY, lambda: root.page("snapshot_references", limit=1))
    past_end = replace(root_cursor, next_step=10)
    _local_error(RecordedHistoryErrorCode.OUTSIDE_RECORDED_RANGE, lambda: root.page(SNAPSHOTS, limit=1, cursor=past_end))


def test_same_manifest_branch_reference_comparison_pages_and_no_shared_recording(tmp_path):
    session, _, selection, path, divergent, early, late = _source(tmp_path)
    root = _service(selection, path).read()
    child = _read_branch(selection, path, divergent)
    first = compare_recorded_snapshot_references(root, child, limit=1)
    assert first.left_span == RecordedStepSpan(0, 6) and first.right_span == first.shared_span == RecordedStepSpan(1, 4)
    assert first.start_step == 1 and first.rows[0].same_reference is True
    assert first.rows[0].left_snapshot_digest == first.rows[0].right_snapshot_digest == divergent.origin_snapshot_digest
    assert first.next_cursor == RecordedComparisonCursor(root.selection, child.selection, 2)
    second = compare_recorded_snapshot_references(root, child, limit=2, cursor=first.next_cursor)
    assert second.next_cursor is None and tuple(row.step for row in second.rows) == (2, 3)
    assert tuple(row.same_reference for row in second.rows) == (False, True)
    assert second.rows[-1].right_snapshot_digest == session.head(divergent).digest
    _local_error(RecordedHistoryErrorCode.WRONG_CURSOR_SCOPE,
                 lambda: compare_recorded_snapshot_references(child, root, limit=2, cursor=first.next_cursor))
    _local_error(RecordedHistoryErrorCode.INCOMPATIBLE_SOURCE, lambda: compare_recorded_snapshot_references(
        root, replace(child, selection=replace(child.selection, source_ref="other source")), limit=1,
    ))
    _local_error(RecordedHistoryErrorCode.INCOMPATIBLE_SOURCE, lambda: compare_recorded_snapshot_references(
        root, replace(child, session_digest="0" * 64), limit=1,
    ))
    # Distinct siblings at different recorded steps have no overlap: absence
    # of alignment is not a mismatch or a fabricated reference.
    a, b = _read_branch(selection, path, early), _read_branch(selection, path, late)
    result = compare_recorded_snapshot_references(a, b, limit=1)
    assert result.left_span == RecordedStepSpan(0, 1) and result.right_span == RecordedStepSpan(4, 5)
    assert result.shared_span is None and result.start_step is None and result.rows == () and result.next_cursor is None
    _local_error(RecordedHistoryErrorCode.OUTSIDE_RECORDED_RANGE, lambda: compare_recorded_snapshot_references(
        a, b, limit=1, cursor=RecordedComparisonCursor(a.selection, b.selection, 0),
    ))


def test_source_pins_profile_and_existing_owner_validation_are_reused(tmp_path):
    _, manifest, selection, path, _, _, _ = _source(tmp_path)
    for name in ("manifest_sha256", "manifest_digest", "branch_digest"):
        _owner_refused(_service(replace(selection, **{name: "0" * 64}), path))
    payload = manifest.to_payload()
    payload["branches"][0]["transitions"][1]["step"] += 1
    raw = canonical_bytes(payload)
    path.write_bytes(raw)
    diagnostic = _owner_refused(_service(replace(selection, manifest_sha256=raw_sha256(raw)), path))
    assert "step breaks the chain" in diagnostic
    _, _, candidate_selection, path, _, _, _ = _source(tmp_path, evidence_label="runtime_candidate")
    assert "reference trace history profile required" in _owner_refused(_service(candidate_selection, path))
    _, _, synthetic_selection, path, _, _, _ = _source(tmp_path, evidence_label="synthetic")
    assert _service(synthetic_selection, path).read().evidence_label == "synthetic"


def test_actual_host_selected_history_revocation_and_independent_detached_source(tmp_path):
    _, _, selection, path, divergent, _, _ = _source(tmp_path)
    child_selection = replace(selection, branch_digest=divergent.digest)
    root_host = EmbeddedReadHost(TRACE_HISTORY_SERVICE, lambda: _service(selection, path))
    child_host = EmbeddedReadHost(TRACE_HISTORY_SERVICE, lambda: _service(child_selection, path))
    root_connection = EmbeddedConsumerTransport().connect(root_host)
    child_connection = EmbeddedConsumerTransport().connect(child_host)

    def route(connection):
        session = connection.host.attach(TRACE_HISTORY_SERVICE)
        return session.service(TRACE_HISTORY_SERVICE.family, contract_ref=TRACE_HISTORY_SERVICE.contract_ref,
                               contract_version=TRACE_HISTORY_SERVICE.contract_version)

    first, second = route(root_connection), route(child_connection)
    a, b = first.read(), second.read()
    old_cursor = a.page(SNAPSHOTS, limit=1).next_cursor
    assert compare_recorded_snapshot_references(a, b, limit=1).rows[0].same_reference is True
    # An altered source is refused on actual later read and attach, not silently refreshed.
    path.write_bytes(b"source altered")
    _owner_refused(first)
    with pytest.raises(ConsumerRefusal) as exc:
        root_connection.host.attach(TRACE_HISTORY_SERVICE)
    assert exc.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    root_connection.close()
    assert first.closed and not second.closed and not root_host.closed
    _owner_refused(first, ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
    _owner_refused(second)
    assert a.page(SNAPSHOTS, limit=1, cursor=old_cursor).rows[0].step == 1
    child_connection.close()
    child_host.close()
    root_host.close()
    wrong = replace(TRACE_HISTORY_SERVICE, contract_version="unsupported")
    with pytest.raises(ConsumerRefusal) as exc:
        _service(selection, path, wrong)
    assert exc.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT


def test_detached_history_and_page_reject_inconsistent_locally_constructed_rows(tmp_path):
    _, _, selection, path, _, _, _ = _source(tmp_path)
    detached = _service(selection, path).read()
    broken = replace(detached.transitions[0], source_snapshot_digest="0" * 64)
    with pytest.raises(ValueError, match="preceding snapshot"):
        replace(detached, transitions=(broken, *detached.transitions[1:]))
    page = detached.page(TRANSITIONS, limit=2)
    with pytest.raises(ValueError, match="continuation"):
        replace(page, next_cursor=None)
    with pytest.raises(ValueError, match="span and position"):
        replace(page, rows=tuple(reversed(page.rows)))
    comparison = compare_recorded_snapshot_references(detached, detached, limit=2)
    with pytest.raises(ValueError, match="overlap"):
        replace(comparison, shared_span=None)
    with pytest.raises(ValueError, match="continuation"):
        replace(comparison, next_cursor=None)
