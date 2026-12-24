"""Actual resource-admitted neutral record commit journal, not sampled Native state."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerDeploymentMode  # noqa: E402
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason  # noqa: E402
from echelon_forge_sdk.contracts.consumer_record_journal import (  # noqa: E402
    NEUTRAL_RECORD_JOURNAL_CAPACITY,
    NEUTRAL_RECORD_JOURNAL_SERVICE,
    NeutralRecordJournalAccess,
    RecordCommitKind,
    RecordJournalRefusal,
    RecordJournalRefusalCode,
)
from python.simulation.consumer_record_journal import NeutralRecordJournalService  # noqa: E402
from python.simulation.native_identity_projection import project_native_world_ref  # noqa: E402
from python.simulation.neutral_record_transfer import (  # noqa: E402
    NeutralRecordTransferError,
    capture_world_record_checkpoint,
    read_world_record,
    record_world_text,
    restore_world_record_checkpoint,
    transfer_world_record,
)
from tests.runtime.bindings.consumer_neutral_owner_fixtures import _endpoint, _pin, _selection  # noqa: E402


def _journal(endpoint, *, ref=NEUTRAL_RECORD_JOURNAL_SERVICE.contract_ref, version="1"):
    return NeutralRecordJournalService(endpoint, contract_ref=ref, contract_version=version)


def _reject_cursor(access, code, *, after, limit=1):
    with pytest.raises(RecordJournalRefusal) as exc:
        access.read_events(after=after, limit=limit)
    assert exc.value.code is code


def _owner_refusal(call, diagnostic):
    with pytest.raises(ConsumerRefusal) as exc:
        call()
    assert exc.value.reason is ConsumerRefusalReason.OWNER_REFUSED
    assert diagnostic in exc.value.diagnostic


def test_snapshot_and_cursor_match_actual_commits_without_consumer_sampling_or_native_progression():
    world = _selection(ef_py.RuntimeFacade(1))
    endpoint, owner = _endpoint()
    first, second = _journal(endpoint), _journal(endpoint)
    assert isinstance(first, NeutralRecordJournalAccess)
    assert first.family is NEUTRAL_RECORD_JOURNAL_SERVICE.family
    assert first.deployment_mode is ConsumerDeploymentMode.EMBEDDED
    baseline = first.snapshot()
    assert baseline.value is None and baseline.cursor.revision == 0
    assert second.snapshot() == baseline
    assert baseline.cursor.source.descriptor_pin == endpoint.descriptor_pin
    assert baseline.cursor.source.artifact_pin == endpoint.artifact_pin
    assert baseline.cursor.source.agent_id == endpoint.member.agent_id
    assert baseline.cursor.source.reset_index == endpoint.member.reset_index
    assert first.read_events(after=baseline.cursor, limit=2).commits == ()

    source = endpoint
    # No consumer reads at all between successful commits. Identical text is
    # still two actual semantic writes, not sampled/duplicated observations.
    for text in ("one Ω\n", "same", "same", ""):
        source = replace(source, expected=record_world_text(source, world, text))
    assert owner.is_current(source.expected)
    current = first.snapshot()
    assert current.cursor.revision == 4 and current.value.text == ""
    assert current.value.kind is RecordCommitKind.WRITE
    assert current.value.copied_from is None
    assert current.value.world_identity == project_native_world_ref(world.world_ref)[0]
    assert current.value.text == read_world_record(world, source).text
    assert world.owner.validate_native_snapshot_expectation(0, world.expectation).current()

    page = first.read_events(after=baseline.cursor, limit=2)
    assert [(c.revision, c.text) for c in page.commits] == [(1, "one Ω\n"), (2, "same")]
    assert page.head == current.cursor and page.has_more
    assert page.oldest_retained_revision == 1
    rest = first.read_events(after=page.next_cursor, limit=99)
    assert [(c.revision, c.text) for c in rest.commits] == [(3, "same"), (4, "")]
    assert rest.commits[-1] == current.value
    assert rest.next_cursor == current.cursor and not rest.has_more
    assert first.read_events(after=current.cursor, limit=1).commits == ()
    assert second.read_events(after=baseline.cursor, limit=2) == page
    assert second.read_events(after=page.next_cursor, limit=99) == rest
    assert second.snapshot() == current
    with pytest.raises(FrozenInstanceError):
        current.cursor.revision = 0

    first.close()
    first.close()
    assert first.closed and not second.closed
    with pytest.raises(ConsumerRefusal) as exc:
        first.snapshot()
    assert exc.value.reason is ConsumerRefusalReason.LOCAL_ACCESS_CLOSED
    assert owner.is_current(source.expected)
    assert second.snapshot() == current


def test_actual_bounded_retention_and_resync_without_silent_catchup():
    world = _selection(ef_py.RuntimeFacade(1))
    endpoint, _ = _endpoint()
    first = _journal(endpoint)
    zero = first.snapshot().cursor
    for index in range(1, NEUTRAL_RECORD_JOURNAL_CAPACITY + 3):
        endpoint = replace(endpoint, expected=record_world_text(endpoint, world, str(index)))
    head = first.snapshot()
    assert head.cursor.revision == NEUTRAL_RECORD_JOURNAL_CAPACITY + 2
    assert head.value.text == str(head.cursor.revision)
    _reject_cursor(first, RecordJournalRefusalCode.CURSOR_EXPIRED, after=zero)
    _reject_cursor(first, RecordJournalRefusalCode.CURSOR_EXPIRED, after=replace(zero, revision=1))
    # Cursor at last-evicted commit is valid iff its immediate next commit
    # remains in retention. Unlike sampled Native indices, commits here are
    # guaranteed contiguous, so no false recovery with an intervening gap.
    resume = first.read_events(after=replace(zero, revision=2), limit=1000)
    assert tuple(c.revision for c in resume.commits) == tuple(range(3, head.cursor.revision + 1))
    assert resume.oldest_retained_revision == 3
    assert resume.commits[-1] == head.value and resume.next_cursor == head.cursor
    assert not resume.has_more
    _reject_cursor(first, RecordJournalRefusalCode.CURSOR_AHEAD, after=replace(head.cursor, revision=head.cursor.revision + 1))
    _reject_cursor(first, RecordJournalRefusalCode.INVALID_CURSOR, after={"revision": 0})
    for invalid in (0, -1, 1.5, True, "1"):
        _reject_cursor(first, RecordJournalRefusalCode.INVALID_LIMIT, after=head.cursor, limit=invalid)
    foreign, _ = _endpoint()
    wrong = _journal(foreign).snapshot().cursor
    _reject_cursor(first, RecordJournalRefusalCode.WRONG_SOURCE, after=wrong)
    # Explicit new snapshot gives coherent resync baseline, not missing old
    # commits. Reattachment to same generation independently can resume.
    fresh = _journal(endpoint)
    assert fresh.snapshot() == head
    assert fresh.read_events(after=resume.next_cursor, limit=4).commits == ()
    assert fresh.read_events(after=replace(zero, revision=2), limit=1000) == resume


def test_transfer_restore_and_refused_mutation_are_actual_destination_commits_only():
    world = _selection(ef_py.RuntimeFacade(1))
    source, _ = _endpoint()
    source_reader = _journal(source)
    source = replace(source, expected=record_world_text(source, world, "actual neutral text"))
    source_before = source_reader.snapshot()
    destination, _ = _endpoint()
    dest_reader = _journal(destination)
    initial = dest_reader.snapshot().cursor
    transferred = transfer_world_record(world, source, destination, intervention_digest="a" * 64, horizon=3)
    child = _selection(transferred.branch)
    dest_current = replace(destination, expected=transferred.record)
    committed, = dest_reader.read_events(after=initial, limit=1).commits
    assert committed.kind is RecordCommitKind.TRANSFER and committed.revision == 1
    assert dest_reader.snapshot().value == committed
    assert committed.text == transferred.record.value.text
    assert committed.world_identity == project_native_world_ref(child.world_ref)[0]
    assert committed.copied_from == project_native_world_ref(world.world_ref)[0]
    assert source_reader.snapshot() == source_before

    with pytest.raises(NeutralRecordTransferError, match="record_stale"):
        record_world_text(destination, child, "refused stale endpoint")
    with pytest.raises(NeutralRecordTransferError, match="text_invalid"):
        record_world_text(dest_current, child, None)
    assert dest_reader.snapshot().value == committed

    checkpoint = capture_world_record_checkpoint(child, dest_current)
    assert dest_reader.snapshot().value == committed  # capture is not a mutation
    receiver, _ = _endpoint()
    receiver_reader = _journal(receiver)
    start = receiver_reader.snapshot().cursor
    restored = restore_world_record_checkpoint(checkpoint, receiver)
    restored_world = _selection(restored.branch)
    row, = receiver_reader.read_events(after=start, limit=1).commits
    assert row.kind is RecordCommitKind.RESTORE and row.revision == 1
    assert row.text == committed.text
    assert row.world_identity == project_native_world_ref(restored_world.world_ref)[0]
    assert row.copied_from == committed.world_identity
    assert source_reader.snapshot() == source_before
    assert dest_reader.snapshot().value == committed
    checkpoint.close()


def test_actual_record_generation_not_world_currentness_or_native_event_stream():
    native = ef_py.RuntimeFacade(1)
    initial_world = _selection(native)
    endpoint, owner = _endpoint()
    access = _journal(endpoint)
    zero = access.snapshot().cursor
    endpoint = replace(endpoint, expected=record_world_text(endpoint, initial_world, "historical attachment"))
    old = access.snapshot()

    native.step_batch()
    with pytest.raises(NeutralRecordTransferError, match="world_state_not_current"):
        read_world_record(initial_world, endpoint)
    # The committed record history remains historical data. It does not
    # silently gain an admitted current Native attachment or event cursor.
    assert access.snapshot() == old
    assert access.read_events(after=zero, limit=2).commits == (old.value,)
    # An actual newly selected World can be attached by the existing owner
    # write route. This explicitly selected *record slot*, not a selected
    # World stream, records that publication too.
    other_world = _selection(ef_py.RuntimeFacade(1))
    endpoint = replace(endpoint, expected=record_world_text(endpoint, other_world, "new attachment"))
    new = access.snapshot()
    assert new.cursor.revision == 2
    assert new.value.world_identity != old.value.world_identity
    assert new.value.world_identity == project_native_world_ref(other_world.world_ref)[0]

    endpoint.roster.reset(episode_seed=4)
    updated = replace(endpoint, member=endpoint.roster.capture_member("record"), expected=owner.capture())
    _owner_refusal(access.snapshot, "member_rejected")
    _owner_refusal(lambda: access.read_events(after=new.cursor, limit=1), "member_rejected")
    fresh = _journal(updated)
    fresh_zero = fresh.snapshot()
    assert fresh_zero.value is None and fresh_zero.cursor.revision == 0
    assert fresh_zero.cursor.source.generation != zero.source.generation
    _reject_cursor(fresh, RecordJournalRefusalCode.WRONG_SOURCE, after=zero)
    endpoint.roster.retire_member(updated.member)
    _owner_refusal(fresh.snapshot, "member_rejected")
    assert old.value.text == "historical attachment"


def test_exact_initial_selection_and_direct_reset_invalidate_generation():
    endpoint, owner = _endpoint()
    access = _journal(endpoint)
    for ref, version in (("different", "1"), (NEUTRAL_RECORD_JOURNAL_SERVICE.contract_ref, "2")):
        with pytest.raises(ConsumerRefusal) as exc:
            _journal(endpoint, ref=ref, version=version)
        assert exc.value.reason is ConsumerRefusalReason.UNSUPPORTED_CONTRACT
    _owner_refusal(lambda: _journal(replace(endpoint, descriptor_pin=_pin(b"not selected"))), "descriptor_pin_mismatch")
    foreign, _ = _endpoint()
    _owner_refusal(lambda: _journal(replace(endpoint, member=foreign.member)), "member_owner_mismatch")
    _owner_refusal(lambda: _journal(replace(endpoint, expected=foreign.expected)), "record_stale")

    # Test actual underlying model reset in isolation (outside roster reset
    # routing) to prove generation, in addition to member epoch, is checked.
    owner.reset(context=None)
    _owner_refusal(access.snapshot, "journal_generation_not_current")
    _owner_refusal(lambda: _journal(endpoint), "record_stale")


def test_prepared_but_refused_write_does_not_publish_journal_or_record(monkeypatch):
    from python.simulation import neutral_record_transfer
    world = _selection(ef_py.RuntimeFacade(1))
    endpoint, owner = _endpoint()
    access = _journal(endpoint)
    baseline = access.snapshot()
    real_resolve = neutral_record_transfer._resolve_endpoint
    checks = 0

    def fail_second_check(selected):
        nonlocal checks
        actual = real_resolve(selected)
        checks += 1
        if checks == 2:
            # Fault injection at the final guarded mutation boundary, after
            # record/event preparation. Not a claim of real Native races.
            raise NeutralRecordTransferError("neutral_record.test_final_check_refused")
        return actual

    with monkeypatch.context() as patch:
        patch.setattr(neutral_record_transfer, "_resolve_endpoint", fail_second_check)
        with pytest.raises(NeutralRecordTransferError, match="test_final_check_refused"):
            record_world_text(endpoint, world, "never committed")
    assert checks == 2
    assert owner.is_current(endpoint.expected)
    assert access.snapshot() == baseline
    assert access.read_events(after=baseline.cursor, limit=8).commits == ()
    expected = record_world_text(endpoint, world, "actually committed")
    assert owner.is_current(expected)
    assert access.snapshot().cursor.revision == 1
    assert access.snapshot().value.text == "actually committed"
