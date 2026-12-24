"""Same-contract, independently prebound actual owner scopes in one local Host."""
from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest

from python.runtime_bootstrap import ensure_repo_imports

ensure_repo_imports()

import ef_py  # noqa: E402

from echelon_forge_sdk.client.transport import EmbeddedConsumerTransport  # noqa: E402
from echelon_forge_sdk.contracts.consumer_host import (  # noqa: E402
    ConsumerRefusalReason,
    LocalScopedReadSessionAccess,
)
from echelon_forge_sdk.contracts.consumer_operations import (  # noqa: E402
    LocalReadAttemptState,
    SelectedReadOperationAccess,
)
from python.simulation.consumer_host import EmbeddedReadBinding, EmbeddedReadHost  # noqa: E402
from python.simulation.consumer_read_journal import LocalReadAttemptJournal  # noqa: E402
from python.simulation.consumer_record import NeutralTextRecordConsumerService  # noqa: E402
from python.simulation.neutral_record_transfer import record_world_text  # noqa: E402
from tests.runtime.bindings.consumer_neutral_owner_fixtures import _selection, _source  # noqa: E402
from tests.runtime.bindings.test_multi_service_consumer_host import (  # noqa: E402
    _RECORD, _ROOM, _assert_refuses, _route,
)
from tests.runtime.bindings.test_multi_service_consumer_host import owner_assembly as owner_assembly  # noqa: E402


@pytest.fixture
def scopes(owner_assembly):
    other_world = _selection(ef_py.RuntimeFacade(1))
    other_endpoint, other_record = _source(other_world, "independent scoped record")
    assert other_world.world_ref != owner_assembly["world"].world_ref
    built_other = []

    def open_other_record():
        reader = NeutralTextRecordConsumerService(
            other_world, other_endpoint,
            contract_ref=_RECORD.contract_ref, contract_version=_RECORD.contract_version,
        )
        built_other.append(reader)
        return reader

    a_id, b_id = uuid4(), uuid4()
    a = replace(owner_assembly["record_binding"], owner_scope_id=a_id, retained_read_limit=4)
    b = EmbeddedReadBinding(_RECORD, open_other_record, retained_read_limit=4, owner_scope_id=b_id)
    return {
        "a": a, "b": b, "built_other": built_other,
        "world": other_world, "endpoint": other_endpoint, "record": other_record,
    }


def test_explicit_scoped_routes_same_contract_through_independent_connections(owner_assembly, scopes):
    host = EmbeddedReadHost(bindings=(scopes["a"], owner_assembly["room_binding"], scopes["b"]))
    foreign = EmbeddedReadHost(bindings=(scopes["a"], scopes["b"]))
    first = EmbeddedConsumerTransport().connect(host)
    second = EmbeddedConsumerTransport().connect(host)
    a, b = first.available_scoped_selections()
    foreign_a, _ = foreign.available_scoped_selections()
    assert first.available_selections() == (_ROOM,)  # never an implicit same-contract route
    assert first.host.available_scoped_selections() == second.available_scoped_selections() == (a, b)
    assert a.selection == b.selection == _RECORD
    assert a.scope.owner_scope_id == scopes["a"].owner_scope_id
    assert b.scope.owner_scope_id == scopes["b"].owner_scope_id
    assert a.scope.host_incarnation == b.scope.host_incarnation != foreign_a.scope.host_incarnation
    assert not hasattr(first.host, "revoke_scope")
    for wrong in (
        _RECORD, scopes["a"].owner_scope_id, owner_assembly["world"].world_ref,
        foreign_a, replace(a, scope=replace(a.scope, owner_scope_id=uuid4())),
        replace(a, selection=replace(_RECORD, contract_version="2")),
        replace(a, selection=_ROOM), a.scope,
    ):
        _assert_refuses(ConsumerRefusalReason.UNSUPPORTED_CONTRACT, lambda: first.host.attach(wrong))
    _assert_refuses(ConsumerRefusalReason.UNSUPPORTED_CONTRACT, lambda: host.revoke_scope(foreign_a.scope))
    assert owner_assembly["built_record"] == scopes["built_other"] == []
    a1, a2 = first.host.attach(a), second.host.attach(a)
    b1, r = first.host.attach(b), second.host.attach(_ROOM)
    assert isinstance(a1, LocalScopedReadSessionAccess)
    assert a1.scoped_access.selection == a and a2.scoped_access.selection == a
    assert b1.scoped_access.selection == b
    assert len({a1.scoped_access.access_id, a2.scoped_access.access_id, b1.scoped_access.access_id}) == 3
    assert r.scoped_access is None
    ar1, ar2, br1 = _route(a1, _RECORD), _route(a2, _RECORD), _route(b1, _RECORD)
    rr = _route(r, _ROOM)
    assert ar1.read().world_ref == owner_assembly["world"].world_ref
    assert ar2.read().text == "selected owner record"
    assert br1.read().world_ref == scopes["world"].world_ref
    assert br1.read().text == "independent scoped record"
    assert rr.read().source_facts["entity"] == owner_assembly["room"].expected_room
    _assert_refuses(ConsumerRefusalReason.UNSUPPORTED_CONTRACT, lambda: _route(a1, _ROOM))

    # A local read-attempt key never crosses sessions or owner scopes even if
    # the selected family/reference/version and caller spelling are the same.
    assert isinstance(ar1, SelectedReadOperationAccess) and isinstance(br1, SelectedReadOperationAccess)
    original = ar1.prepare_read("key", correlation="A")
    independent = br1.prepare_read("key", correlation="B")
    assert original.reference.session_scope == a1.scoped_access.access_id
    assert independent.reference.session_scope == b1.scoped_access.access_id
    _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH,
                    lambda: br1.execute_read(original.reference))
    _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH,
                    lambda: ar2.execute_read(original.reference))
    assert ar1.execute_read(original.reference).reading.text == "selected owner record"
    assert br1.execute_read(independent.reference).reading.text == "independent scoped record"

    old_access = a1.scoped_access
    a1.close()
    assert ar1.closed and not ar2.closed and not br1.closed and not rr.closed
    replacement = first.host.attach(a)
    assert replacement.scoped_access.selection == a
    assert replacement.scoped_access.access_id != old_access.access_id
    replacement_reader = _route(replacement, _RECORD)
    host.revoke_scope(a.scope)
    host.revoke_scope(a.scope)  # explicit idempotent local revocation
    assert not host.closed
    assert first.available_scoped_selections() == second.available_scoped_selections() == (b,)
    assert a1.scoped_access == old_access  # detached identity only, not reusable
    assert a2.closed and replacement.closed
    assert not b1.closed and not r.closed
    for call in (ar2.read, replacement_reader.read, lambda: second.host.attach(a)):
        _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, call)
    assert br1.read().text == "independent scoped record"
    assert rr.read().source_facts["entity"] == owner_assembly["room"].expected_room
    assert owner_assembly["record"].is_current(owner_assembly["endpoint"].expected)
    assert scopes["record"].is_current(scopes["endpoint"].expected)
    first.close()
    assert b1.closed and not r.closed
    host.close()
    assert r.closed and owner_assembly["record"].is_current(owner_assembly["endpoint"].expected)
    _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, host.available_scoped_selections)
    second.close()
    foreign.close()


def test_stale_selected_scope_cannot_fallback_to_same_contract_other_owner(owner_assembly, scopes):
    host = EmbeddedReadHost(bindings=(scopes["a"], scopes["b"]))
    a, b = host.available_scoped_selections()
    session_a, session_b = host.attach(a), host.attach(b)
    reader_a, reader_b = _route(session_a, _RECORD), _route(session_b, _RECORD)
    historical = reader_a.read()
    new_record = record_world_text(owner_assembly["endpoint"], owner_assembly["world"], "changed A")
    assert owner_assembly["record"].is_current(new_record)
    _assert_refuses(ConsumerRefusalReason.OWNER_REFUSED, reader_a.read)
    _assert_refuses(ConsumerRefusalReason.OWNER_REFUSED, lambda: host.attach(a))
    assert owner_assembly["built_record"][-1].closed
    assert len(scopes["built_other"]) == 1  # stale read never invoked another factory
    assert not reader_b.closed and reader_b.read().text == "independent scoped record"
    # Advertising a selected route is not a claim that its owner is current.
    assert host.available_scoped_selections() == (a, b)
    assert historical.text == "selected owner record"
    host.close()
    assert owner_assembly["record"].is_current(new_record)
    assert scopes["record"].is_current(scopes["endpoint"].expected)


def test_scope_revocation_drains_all_selected_contracts_on_cleanup_failure(owner_assembly, scopes, monkeypatch):
    # One explicitly selected assembly scope may group several service routes.
    scoped_room = replace(owner_assembly["room_binding"], owner_scope_id=scopes["a"].owner_scope_id)
    host = EmbeddedReadHost(bindings=(scoped_room, scopes["a"], scopes["b"]))
    room, a, b = host.available_scoped_selections()
    assert room.scope == a.scope
    sessions = (host.attach(room), host.attach(a), host.attach(a), host.attach(b))
    readers = (_route(sessions[0], _ROOM), *(_route(s, _RECORD) for s in sessions[1:]))

    def broken_close():
        raise RuntimeError("unexpected scoped cleanup failure")

    monkeypatch.setattr(owner_assembly["built_room"][0], "close", broken_close)
    with pytest.raises(RuntimeError, match="unexpected scoped cleanup failure"):
        host.revoke_scope(a.scope)
    assert all(session.closed for session in sessions[:3])
    assert all(reader.closed for reader in readers[:3])
    assert all(reader.closed for reader in owner_assembly["built_record"])
    assert host.available_scoped_selections() == (b,)
    _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, lambda: host.attach(room))
    _assert_refuses(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED, lambda: host.attach(a))
    assert readers[3].read().text == "independent scoped record"
    assert owner_assembly["room_runtime"].runtime_entity_ref_is_current(owner_assembly["room"].expected_room)
    assert owner_assembly["record"].is_current(owner_assembly["endpoint"].expected)
    host.close()


def test_scope_assembly_refuses_ambiguity_and_invalid_scope_before_opening(owner_assembly, scopes):
    with pytest.raises(TypeError, match="exact UUID"):
        replace(scopes["a"], owner_scope_id="raw label")
    for bindings in ((scopes["a"], scopes["a"]), (scopes["b"], replace(scopes["a"], owner_scope_id=scopes["b"].owner_scope_id))):
        with pytest.raises(ValueError, match="duplicate embedded read service selection"):
            EmbeddedReadHost(bindings=bindings)
    legacy = owner_assembly["record_binding"]
    for bindings in ((legacy, scopes["a"]), (scopes["a"], legacy)):
        with pytest.raises(ValueError, match="cannot mix unscoped and scoped"):
            EmbeddedReadHost(bindings=bindings)
    host = EmbeddedReadHost(bindings=(scopes["a"], scopes["b"]))
    known_scope = host.available_scoped_selections()[0].scope
    for bad_scope in (known_scope.owner_scope_id, replace(known_scope, owner_scope_id=uuid4())):
        _assert_refuses(ConsumerRefusalReason.UNSUPPORTED_CONTRACT, lambda: host.revoke_scope(bad_scope))
    assert owner_assembly["built_record"] == scopes["built_other"] == []
    host.close()


def test_independent_scoped_journal_namespaces_recover_metadata_after_scope_revocation(owner_assembly, scopes, tmp_path):
    first_journal = LocalReadAttemptJournal.create(
        tmp_path / "first.db", journal_id=uuid4(), selection=_RECORD, capacity=4,
    )
    second_journal = LocalReadAttemptJournal.create(
        tmp_path / "second.db", journal_id=uuid4(), selection=_RECORD, capacity=4,
    )
    a_binding = replace(scopes["a"], attempt_journal=first_journal)
    b_binding = replace(scopes["b"], attempt_journal=second_journal)
    try:
        with pytest.raises(ValueError, match="journal cannot span distinct"):
            EmbeddedReadHost(bindings=(a_binding, replace(b_binding, attempt_journal=first_journal)))
        host = EmbeddedReadHost(bindings=(a_binding, b_binding))
        a, b = host.available_scoped_selections()
        ar, br = _route(host.attach(a), _RECORD), _route(host.attach(b), _RECORD)
        first = ar.prepare_read("same", correlation="A").reference
        second = br.prepare_read("same", correlation="B").reference
        assert ar.execute_read(first).state is LocalReadAttemptState.READ_RETURNED
        assert br.execute_read(second).state is LocalReadAttemptState.READ_RETURNED
        host.revoke_scope(a.scope)
        assert ar.closed and not br.closed
        recovery = first_journal.recovery_access()
        metadata = recovery.recover_read_metadata(first)
        assert metadata.state is LocalReadAttemptState.READ_RETURNED
        assert not hasattr(metadata, "reading")
        _assert_refuses(ConsumerRefusalReason.READ_ATTEMPT_SCOPE_MISMATCH,
                        lambda: recovery.recover_read_metadata(second))
        assert br.read().text == "independent scoped record"
        host.close()
        recovery.close()
    finally:
        first_journal.close()
        second_journal.close()
