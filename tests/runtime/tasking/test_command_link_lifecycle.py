from __future__ import annotations

import pytest

from python.tasking_contracts.common.command_link import ScriptedCommandLink


def _link(seed: int = 19) -> ScriptedCommandLink:
    return ScriptedCommandLink(
        active_node_ids=("lead", "wing", "reserve"),
        command_edges=(("lead", "wing"), ("reserve", "wing")),
        seed=seed,
    )


def _send(link: ScriptedCommandLink, **kwargs):
    return link.send(
        source_node_id="lead",
        target_node_id="wing",
        payload=("opaque",),
        clock_s=kwargs.pop("clock_s", 0.0),
        **kwargs,
    )


def test_default_delay_preserves_order_and_opaque_payload_identity() -> None:
    link = _link()
    later = _send(link, delay_s=0.3)
    first = _send(link, delay_s=0.1 + 0.2)
    earliest = _send(link, delay_s=0.1)
    assert link.deliver(clock_s=0.05) == ()
    assert link.deliver(clock_s=0.3) == (earliest, later, first)
    assert later.expires_at_s is None
    assert link.counts == {"queued": 3, "delivered": 3}
    assert link.pending == ()


@pytest.mark.parametrize("delay_s", [0.2, 1.0])
def test_expiration_wins_at_exact_boundary_even_before_delivery(delay_s: float) -> None:
    link = _link()
    _send(link, delay_s=delay_s, ttl_s=0.2)
    assert link.deliver(clock_s=0.2) == ()
    assert link.pending == ()
    assert link.counts == {"queued": 1, "expired": 1}
    assert link.receipts[-1].clock_s == 0.2


def test_loss_is_seeded_and_reset_replays_receipts() -> None:
    link = _link()

    def run():
        for _ in range(32):
            _send(link, drop_prob=0.5)
        delivered = link.deliver(clock_s=0.0)
        return delivered, link.receipts, link.counts

    first = run()
    assert 0 < first[2]["dropped"] < 32
    assert first[2]["delivered"] + first[2]["dropped"] == 32
    link.reset()
    assert link.counts == {}
    assert link.receipts == ()
    assert run() == first
    other = _link(seed=20)
    for _ in range(32):
        _send(other, drop_prob=0.5)
    other.deliver(clock_s=0.0)
    assert other.receipts != first[1]


@pytest.mark.parametrize("failed_node", ["lead", "wing"])
def test_unavailable_node_cancels_pending_and_restore_requires_new_send(failed_node: str) -> None:
    link = _link()
    _send(link, delay_s=1.0)
    link.set_node_available(failed_node, available=False, clock_s=0.1)
    assert link.counts == {"queued": 1, "cancelled": 1}
    with pytest.raises(KeyError, match="active graph nodes"):
        _send(link, clock_s=0.1)
    link.set_node_available(failed_node, available=True, clock_s=0.2)
    assert link.deliver(clock_s=1.0) == ()
    replacement = _send(link, clock_s=1.0)
    assert link.deliver(clock_s=1.0) == (replacement,)


def test_leader_loss_keeps_unrelated_reassignment_delivery() -> None:
    link = _link()
    _send(link, delay_s=1.0)
    replacement = link.send(
        source_node_id="reserve",
        target_node_id="wing",
        payload=("replacement",),
        clock_s=0.0,
        delay_s=1.0,
    )
    link.set_node_available("lead", available=False, clock_s=0.1)
    assert link.deliver(clock_s=1.0) == (replacement,)
    assert link.counts == {"queued": 2, "cancelled": 1, "delivered": 1}


@pytest.mark.parametrize(
    "kwargs",
    [
        {"delay_s": -1},
        {"delay_s": float("inf")},
        {"clock_s": float("nan")},
        {"ttl_s": 0},
        {"ttl_s": -1},
        {"drop_prob": -0.1},
        {"drop_prob": 1.1},
        {"clock_s": 1e308, "delay_s": 1e308},
    ],
)
def test_bad_transport_settings_do_not_queue_or_advance_state(kwargs: dict) -> None:
    link = _link()
    with pytest.raises(ValueError):
        _send(link, **kwargs)
    assert link.pending == link.receipts == ()
    assert _send(link).sequence == 1


def test_authority_clock_and_close_fail_closed() -> None:
    link = _link()
    with pytest.raises(ValueError, match="undeclared command edge"):
        link.send(source_node_id="wing", target_node_id="lead", payload=(), clock_s=0.0)
    _send(link, clock_s=1.0)
    with pytest.raises(ValueError, match="backwards"):
        link.deliver(clock_s=0.5)
    link.close()
    assert link.pending == ()
    with pytest.raises(RuntimeError, match="closed"):
        link.reset()
    with pytest.raises(RuntimeError, match="closed"):
        link.deliver(clock_s=1.0)


def test_receipts_are_bounded_but_totals_and_instances_are_isolated() -> None:
    link, other = _link(), _link()
    for _ in range(300):
        _send(link, drop_prob=1.0)
    assert len(link.receipts) == 256
    assert link.counts == {"dropped": 300}
    assert other.pending == other.receipts == ()
    assert other.counts == {}
    link.reset(seed=41)
    assert _send(link).sequence == 1


def test_explicit_transport_is_independent_of_legacy_command_edges():
    link = ScriptedCommandLink(
        active_node_ids=("lead", "wing", "reserve"), command_edges=(("lead", "wing"),),
        transport_edges=(("wing", "lead"),),
    )
    # A reachable report path grants no command permission. This owner only
    # transports opaque bytes; the Joint/domain owner separately admits orders.
    report = link.send(source_node_id="wing", target_node_id="lead", payload=b"report", clock_s=0)
    assert link.deliver(clock_s=0) == (report,)
    with pytest.raises(ValueError, match="undeclared transport edge"):
        _send(link)
    assert link.counts == {"queued": 1, "delivered": 1}


def test_non_tree_transport_relation_allows_cycles_and_multiple_sources_without_transitive_routes():
    link = ScriptedCommandLink(
        active_node_ids=("lead", "reserve", "wing", "remote"),
        command_edges=(("lead", "wing"),),
        transport_edges=(("lead", "wing"), ("reserve", "wing"), ("wing", "lead"), ("wing", "remote")),
    )
    try:
        # Valid domain cycles/multiple incoming edges are not recursive build
        # dependencies or a single-parent tree. Delivery interprets no payload.
        first = link.send(source_node_id="lead", target_node_id="wing", payload=b"a", clock_s=0, delay_s=0.2)
        sibling = link.send(source_node_id="reserve", target_node_id="wing", payload=b"b", clock_s=0, delay_s=0.2)
        reverse = link.send(source_node_id="wing", target_node_id="lead", payload=b"report", clock_s=0, delay_s=0.2)
        with pytest.raises(ValueError, match="undeclared transport edge"):
            link.send(source_node_id="lead", target_node_id="remote", payload=b"no implicit relay", clock_s=0)
        assert link.pending == (first, sibling, reverse)
        link.set_edge_available("lead", "wing", available=False, clock_s=0.1)
        assert link.pending == (sibling, reverse)
        assert link.deliver(clock_s=0.2) == (sibling, reverse)
        assert link.counts == {"queued": 3, "cancelled": 1, "delivered": 2}
        # Recovery is availability publication, not retransmission or a grant.
        link.set_edge_available("lead", "wing", available=True, clock_s=0.2)
        assert link.deliver(clock_s=0.2) == ()
        fresh = link.send(source_node_id="lead", target_node_id="wing", payload=b"fresh", clock_s=0.2)
        assert link.deliver(clock_s=0.2) == (fresh,)
    finally:
        link.close()


def test_edge_failure_and_recovery_preserve_unrelated_traffic():
    link = _link()
    _send(link, delay_s=1)
    other = link.send(source_node_id="reserve", target_node_id="wing", payload=b"independent", clock_s=0, delay_s=1)
    link.set_edge_available("lead", "wing", available=False, clock_s=0.1)
    with pytest.raises(ValueError, match="unavailable"):
        _send(link, clock_s=0.1)
    assert link.deliver(clock_s=1) == (other,)
    link.set_edge_available("lead", "wing", available=True, clock_s=1)
    assert link.deliver(clock_s=1) == ()
    fresh = _send(link, clock_s=1)
    assert link.deliver(clock_s=1) == (fresh,)
    assert link.counts == {"queued": 3, "cancelled": 1, "delivered": 2}


def test_topology_preflight_accepts_unavailable_declared_edge_without_recovering_it():
    link = _link()
    link.set_edge_available("lead", "wing", available=False, clock_s=0)
    state = link.snapshot()
    link.require_declared_transport_edge("lead", "wing")
    with pytest.raises(ValueError, match="unavailable"):
        link.require_route("lead", "wing")
    with pytest.raises(ValueError, match="undeclared command edge"):
        link.require_declared_transport_edge("wing", "lead")
    assert link.pending == link.receipts == () and link.counts == {}
    link.restore(state)
    with pytest.raises(ValueError, match="unavailable"):
        link.require_route("lead", "wing")
    link.close()
    with pytest.raises(RuntimeError, match="closed"):
        link.require_declared_transport_edge("lead", "wing")


def test_published_envelopes_and_receipts_have_no_shared_writable_field_dictionary():
    from dataclasses import FrozenInstanceError

    source = _link()
    sent = _send(source, delay_s=3)
    history = source.snapshot()
    child = source.fork()
    restored = _link()
    try:
        for value, name, replacement in (
            (sent, "deliver_at_s", 0), (source.receipts[0], "outcome", "delivered"),
            (child.pending[0], "sequence", 99), (child.receipts[0], "clock_s", 7),
        ):
            with pytest.raises(TypeError):
                vars(value)[name] = replacement
            with pytest.raises(FrozenInstanceError):
                setattr(value, name, replacement)
        restored.restore(history)
        for link in (source, child, restored):
            assert link.deliver(clock_s=0) == ()
            assert link.receipts[0].outcome == "queued" and link.receipts[0].clock_s == 0
            item, = link.deliver(clock_s=3)
            assert item == sent and item.sequence == 1 and item.deliver_at_s == 3
    finally:
        for link in (source, child, restored):
            link.close()


def test_transport_checkpoint_replays_rng_queue_expiry_and_receipts_independently():
    link = _link()
    _send(link, delay_s=0.2, ttl_s=0.2)
    _send(link, delay_s=0.4, ttl_s=2)
    link.set_node_available("reserve", available=False, clock_s=0)
    checkpoint = link.snapshot()
    fork = link.fork()

    def run(owner):
        for index in range(20):
            owner.send(source_node_id="lead", target_node_id="wing", payload=(index,),
                       clock_s=0.1, delay_s=0.1, drop_prob=0.5)
        return owner.deliver(clock_s=0.4), owner.receipts, owner.counts

    expected = run(link)
    assert fork.counts == {"queued": 2}
    assert run(fork) == expected
    link.restore(checkpoint)
    assert run(link) == expected
    link.close()
    fresh = _link(seed=0)
    fresh.restore(checkpoint)
    assert run(fresh) == expected
    assert fresh.counts["expired"] == 1
    with pytest.raises(KeyError):
        fresh.send(source_node_id="reserve", target_node_id="wing", payload=(), clock_s=0.4)


def test_checkpoint_retains_edge_failure_but_never_restores_another_topology():
    link = _link()
    link.set_edge_available("lead", "wing", available=False, clock_s=0)
    checkpoint = link.snapshot()
    link.reset()
    link.restore(checkpoint)
    with pytest.raises(ValueError, match="unavailable"):
        _send(link)
    other = ScriptedCommandLink(active_node_ids=("lead", "wing", "reserve"), command_edges=(("lead", "wing"),))
    before = other.snapshot()
    with pytest.raises(ValueError, match="owner_mismatch"):
        other.restore(checkpoint)
    assert other.pending == other.receipts == ()
    other.restore(before)
    assert _send(other).sequence == 1


def test_checkpoint_refuses_mutable_aliases_including_mapping_proxy():
    from dataclasses import dataclass
    from types import MappingProxyType

    @dataclass(frozen=True)
    class Payload:
        data: tuple

    class MutableSubclass(Payload):
        pass

    subclass = MutableSubclass(())
    subclass.pending = []
    extra_storage = Payload(())
    object.__setattr__(extra_storage, "owner_cache", [])
    for payload in ({"mutable": 1}, ([1],), MappingProxyType({"aliased": 1}), subclass, extra_storage):
        link = _link()
        envelope = link.send(source_node_id="lead", target_node_id="wing", payload=payload, clock_s=0)
        with pytest.raises(TypeError, match="mutable_payload_unsupported"):
            link.snapshot()
        assert link.deliver(clock_s=0) == (envelope,)


def test_checkpoint_is_owner_issued_and_not_serializable():
    import copy
    import pickle

    from python.tasking_contracts.common.command_link import CommandLinkCheckpoint

    with pytest.raises(TypeError, match="owner_issued"):
        CommandLinkCheckpoint()
    checkpoint = _link().snapshot()
    for operation in (copy.copy, copy.deepcopy, pickle.dumps):
        with pytest.raises(TypeError, match="not_transferable"):
            operation(checkpoint)
    with pytest.raises(TypeError, match="snapshot_kind"):
        _link().restore({})
    with pytest.raises(AttributeError, match="checkpoint_immutable"):
        checkpoint._state = None


def test_checkpoint_rejects_non_field_inherited_slot_storage():
    from dataclasses import dataclass

    class InheritedStorage:
        __slots__ = ("pending",)

    @dataclass(frozen=True)
    class Payload(InheritedStorage):
        value: tuple

    payload = Payload(("immutable-field",))
    object.__setattr__(payload, "pending", [])
    link = _link()
    link.send(source_node_id="lead", target_node_id="wing", payload=payload, clock_s=0)
    for operation in (link.snapshot, link.fork):
        with pytest.raises(TypeError, match="mutable_payload_unsupported"):
            operation()


def test_checkpoint_supports_closed_frozen_field_slots():
    from dataclasses import dataclass

    @dataclass(frozen=True, slots=True)
    class Payload:
        value: tuple

    link = _link()
    envelope = link.send(source_node_id="lead", target_node_id="wing", payload=Payload((1, b"ok")), clock_s=0)
    fork = link.fork()
    assert fork.deliver(clock_s=0) == (envelope,)
    assert link.pending == (envelope,)


def _transport_state(link):
    return link.snapshot()._state


def test_edge_writer_scopes_are_exclusive_and_batch_cancel_keeps_unrelated_traffic():
    link = ScriptedCommandLink(active_node_ids=("lead", "wing", "reserve"), command_edges=(),
        transport_edges=(("lead", "wing"), ("wing", "lead"), ("reserve", "wing")))
    edges = (("lead", "wing"), ("wing", "lead"))
    writer = link.bind_edge_availability_writer("range", edges)
    sibling = link.bind_edge_availability_writer("independent", (("reserve", "wing"),))
    assert writer.writer_id == "range" and writer.edges == tuple(sorted(edges))
    sent = [link.send(source_node_id=source, target_node_id=target, payload=(source,),
                     clock_s=0, delay_s=1) for source, target in (*edges, ("reserve", "wing"))]
    before = _transport_state(link)
    with pytest.raises(ValueError, match="edge_writer_overlap"):
        link.bind_edge_availability_writer("conflict", (("reserve", "wing"), edges[0]))
    with pytest.raises(ValueError, match="edge_writer_overlap"):
        link.set_edge_available(*edges[0], available=False, clock_s=0.1)
    assert _transport_state(link) == before
    link.commit_edge_availability(writer, availability_by_edge=dict.fromkeys(edges, False), clock_s=0.1)
    assert link.pending == (sent[2],)
    assert [row.sequence for row in link.receipts[-2:]] == [sent[0].sequence, sent[1].sequence]
    assert link.counts == {"queued": 3, "cancelled": 2}
    link.commit_edge_availability(sibling, availability_by_edge={("reserve", "wing"): True}, clock_s=0.1)
    link.commit_edge_availability(writer, availability_by_edge=dict.fromkeys(edges, True), clock_s=0.2)
    assert link.deliver(clock_s=1) == (sent[2],)
    # Recovery changes neither topology nor current Agency/command admission.
    with pytest.raises(ValueError, match="undeclared"):
        link.require_route("lead", "reserve")
    assert link.fork()._command_edges == frozenset()


@pytest.mark.parametrize("fault", ["missing", "extra", "bool", "nan", "backwards", "foreign", "wrong_kind"])
def test_invalid_edge_batch_keeps_every_transport_value_and_writer(fault):
    link = _link()
    edges = (("lead", "wing"), ("reserve", "wing"))
    writer = link.bind_edge_availability_writer("range", edges)
    _send(link, clock_s=1, delay_s=1)
    before = _transport_state(link)
    candidate, clock, selected = dict.fromkeys(edges, False), 1.5, writer
    foreign = _link()
    if fault == "missing":
        candidate.pop(edges[1])
    elif fault == "extra":
        candidate[("wing", "lead")] = False
    elif fault == "bool":
        candidate[edges[1]] = 0
    elif fault == "nan":
        clock = float("nan")
    elif fault == "backwards":
        clock = 0.5
    elif fault == "foreign":
        selected = foreign.bind_edge_availability_writer("foreign", edges)
    else:
        selected = before
    with pytest.raises((TypeError, ValueError)):
        link.commit_edge_availability(selected, availability_by_edge=candidate, clock_s=clock)
    assert _transport_state(link) == before
    link.commit_edge_availability(writer, availability_by_edge=dict.fromkeys(edges, False), clock_s=1)
    assert link.pending == () and link.counts == {"queued": 1, "cancelled": 1}


@pytest.mark.parametrize("label,edges", [("", (("lead", "wing"),)), (1, (("lead", "wing"),)),
    ("range", ()), ("range", (("lead", "wing"), ("lead", "wing"))),
    ("range", (["lead", "wing"],)), ("range", (("wing", "lead"),))])
def test_bad_writer_selection_publishes_no_reservations_or_state(label, edges):
    link = _link()
    before = _transport_state(link)
    with pytest.raises(ValueError):
        link.bind_edge_availability_writer(label, edges)
    assert _transport_state(link) == before
    writer = link.bind_edge_availability_writer("valid", (("lead", "wing"),))
    link.commit_edge_availability(writer, availability_by_edge={("lead", "wing"): True}, clock_s=0)


@pytest.mark.parametrize("transition", ["reset", "restore", "close", "writer_close"])
def test_edge_writer_is_retired_by_owner_lifecycle_even_for_equal_values(transition):
    link = _link()
    edges = (("lead", "wing"),)
    writer = link.bind_edge_availability_writer("range", edges)
    checkpoint = link.snapshot()
    if transition == "writer_close":
        writer.close()
    elif transition == "restore":
        link.restore(checkpoint)
    else:
        getattr(link, transition)()
    before = _transport_state(link) if transition != "close" else None
    with pytest.raises((RuntimeError, ValueError), match="closed|not_current"):
        link.commit_edge_availability(writer, availability_by_edge={edges[0]: False}, clock_s=0)
    if transition != "close":
        assert _transport_state(link) == before
        replacement = link.bind_edge_availability_writer("replacement", edges)
        writer.close()  # A retired writer cannot release a replacement's scope.
        with pytest.raises(ValueError, match="overlap"):
            link.set_edge_available(*edges[0], available=True, clock_s=0)
        link.commit_edge_availability(replacement, availability_by_edge={edges[0]: False}, clock_s=0)


def test_writer_release_and_history_do_not_retain_owner_or_restore_authority():
    import gc
    from weakref import ref

    link = _link()
    edge = ("lead", "wing")
    writer = link.bind_edge_availability_writer("range", (edge,))
    link.commit_edge_availability(writer, availability_by_edge={edge: False}, clock_s=0)
    checkpoint = link.snapshot()
    child = link.fork()
    before = _transport_state(link)
    # Only values transfer. The independent receiver can bind fresh authority.
    fresh = child.bind_edge_availability_writer("receiver", (edge,))
    with pytest.raises(ValueError, match="not_current"):
        child.commit_edge_availability(writer, availability_by_edge={edge: True}, clock_s=0)
    child.commit_edge_availability(fresh, availability_by_edge={edge: True}, clock_s=0)
    assert _transport_state(link) == before
    writer_ref = ref(writer)
    del writer
    gc.collect()
    assert writer_ref() is None
    with pytest.raises(ValueError, match="unavailable"):
        link.require_route(*edge)  # Reservation release does not recover the edge.
    link.set_edge_available(*edge, available=True, clock_s=0)
    writer = link.bind_edge_availability_writer("not-owner-lifetime", (edge,))
    owner_ref = ref(link)
    del link
    gc.collect()
    assert owner_ref() is None
    writer.close()
    child.restore(checkpoint)
    with pytest.raises(ValueError, match="not_current"):
        child.commit_edge_availability(fresh, availability_by_edge={edge: True}, clock_s=0)


def test_writer_is_owner_issued_immutable_and_not_serializable():
    import copy
    import pickle

    from python.tasking_contracts.common.command_link import CommandLinkEdgeWriter

    with pytest.raises(TypeError, match="owner_issued"):
        CommandLinkEdgeWriter()
    owner = _link()
    writer = owner.bind_edge_availability_writer("range", (("lead", "wing"),))
    with pytest.raises(AttributeError, match="immutable"):
        writer._edges = ()
    for operation in (copy.copy, copy.deepcopy, pickle.dumps):
        with pytest.raises(TypeError, match="not_transferable"):
            operation(writer)


def test_input_conversion_rechecks_writer_after_reentrant_retirement():
    link = _link()
    edge = ("lead", "wing")
    writer = link.bind_edge_availability_writer("range", (edge,))
    before = _transport_state(link)

    class RetiringClock:
        def __float__(self):
            writer.close()
            return 0.0

    with pytest.raises(ValueError, match="not_current"):
        link.commit_edge_availability(writer, availability_by_edge={edge: False}, clock_s=RetiringClock())
    assert _transport_state(link) == before
    link.set_edge_available(*edge, available=True, clock_s=0)


def test_overlap_binding_and_failed_restore_preserve_existing_and_free_scopes():
    link = _link()
    first, free = ("lead", "wing"), ("reserve", "wing")
    writer = link.bind_edge_availability_writer("first", (first,))
    before = _transport_state(link)
    with pytest.raises(ValueError, match="overlap"):
        link.bind_edge_availability_writer("partial", (free, first))
    sibling = link.bind_edge_availability_writer("still-free", (free,))
    wrong = ScriptedCommandLink(active_node_ids=("lead", "wing"), command_edges=(first,)).snapshot()
    with pytest.raises(ValueError, match="owner_mismatch"):
        link.restore(wrong)
    assert _transport_state(link) == before
    link.commit_edge_availability(writer, availability_by_edge={first: False}, clock_s=0)
    link.commit_edge_availability(sibling, availability_by_edge={free: True}, clock_s=0)


def test_noop_batch_keeps_receipts_and_unrelated_pending_and_sibling_writer():
    link = _link()
    first, free = ("lead", "wing"), ("reserve", "wing")
    writer = link.bind_edge_availability_writer("first", (first,))
    sibling = link.bind_edge_availability_writer("sibling", (free,))
    queued = _send(link, delay_s=1)
    before = _transport_state(link)
    link.commit_edge_availability(sibling, availability_by_edge={free: True}, clock_s=0)
    assert _transport_state(link) == before
    link.commit_edge_availability(writer, availability_by_edge={first: True}, clock_s=0)
    assert _transport_state(link) == before and link.pending == (queued,)


def _relay_link(**options):
    return ScriptedCommandLink(
        active_node_ids=("lead", "relay", "wing", "reserve"), command_edges=(("lead", "wing"),),
        transport_edges=(("lead", "relay"), ("relay", "wing"), ("lead", "reserve"), ("reserve", "wing")),
        transport_routes=options.pop("transport_routes", {("lead", "wing"): ("lead", "relay", "wing")}),
        **options,
    )


def test_explicit_relay_preserves_ultimate_sender_payload_and_one_end_to_end_receipt():
    routes = {("lead", "wing"): ("lead", "relay", "wing")}
    link = _relay_link(transport_routes=routes)
    routes.clear()  # Host mapping is not live topology.
    selected = link.transport_routes
    with pytest.raises(TypeError):
        selected[("lead", "wing")] = ("lead", "reserve", "wing")
    with pytest.raises(ValueError, match="undeclared transport edge"):
        link.require_declared_transport_edge("lead", "wing")
    with pytest.raises(ValueError, match="undeclared transport edge"):
        link.bind_edge_availability_writer("not-a-hop", (("lead", "wing"),))
    sent = _send(link, delay_s=0.2)
    assert link.deliver(clock_s=0.1) == ()
    assert link.deliver(clock_s=0.2) == (sent,)
    assert (sent.source_node_id, sent.target_node_id, sent.payload) == ("lead", "wing", ("opaque",))
    assert [(r.source_node_id, r.target_node_id, r.outcome) for r in link.receipts] == [
        ("lead", "wing", "queued"), ("lead", "wing", "delivered"),
    ]
    assert link.transport_routes == selected and link.counts == {"queued": 1, "delivered": 1}


@pytest.mark.parametrize("routes", [
    {("lead", "wing"): ("lead", "relay")},
    {("lead", "wing"): ("lead", "relay", "lead", "wing")},
    {("lead", "wing"): ("lead", "unknown", "wing")},
    {("lead", "wing"): ("lead", "wing", "relay")},
    {("lead", "wing"): ("lead", "relay", "reserve", "wing")},
    {("lead", "wing"): ["lead", "relay", "wing"]},
    {("lead", "relay"): ("lead", "reserve", "relay")},
    {"lead": ("lead", "relay", "wing")},
])
def test_explicit_relay_rejects_ambiguous_cyclic_or_undeclared_paths(routes):
    with pytest.raises(ValueError, match="relay"):
        _relay_link(transport_routes=routes)


@pytest.mark.parametrize("failure", ["first_hop", "last_hop", "relay"])
def test_relay_outage_cancels_only_affected_queued_work_and_recovery_needs_new_send(failure):
    link = _relay_link()
    lost = _send(link, delay_s=1)
    unaffected = link.send(source_node_id="reserve", target_node_id="wing", payload=b"independent", clock_s=0, delay_s=1)
    if failure == "relay":
        link.set_node_available("relay", available=False, clock_s=0.1)
    else:
        edge = ("lead", "relay") if failure == "first_hop" else ("relay", "wing")
        writer = link.bind_edge_availability_writer("hop-owner", (edge,))
        link.commit_edge_availability(writer, availability_by_edge={edge: False}, clock_s=0.1)
    assert link.pending == (unaffected,)
    assert link.receipts[-1].sequence == lost.sequence and link.receipts[-1].outcome == "cancelled"
    before = link.snapshot()._state
    with pytest.raises((KeyError, ValueError), match="active graph nodes|unavailable"):
        _send(link, clock_s=0.1)
    assert link.snapshot()._state == before  # No sequence/clock/RNG advancement.
    assert link.deliver(clock_s=1) == (unaffected,)
    if failure == "relay":
        link.set_node_available("relay", available=True, clock_s=1)
    else:
        link.commit_edge_availability(writer, availability_by_edge={edge: True}, clock_s=1)
    assert link.deliver(clock_s=1) == ()
    fresh = _send(link, clock_s=1)
    assert link.deliver(clock_s=1) == (fresh,)
    assert link.transport_routes == {("lead", "wing"): ("lead", "relay", "wing")}


def test_relay_checkpoint_fork_restore_and_reset_keep_exact_routes_rng_and_expiry():
    link = _relay_link(seed=19)
    _send(link, delay_s=0.2, ttl_s=0.2)
    checkpoint = link.snapshot()
    child = link.fork()

    def run(owner):
        for index in range(20):
            owner.send(source_node_id="lead", target_node_id="wing", payload=(index,),
                       clock_s=0.1, delay_s=0.1, drop_prob=0.5)
        return owner.deliver(clock_s=0.2), owner.receipts, owner.counts

    expected = run(link)
    assert expected[2]["expired"] == 1 and 0 < expected[2]["dropped"] < 20
    assert run(child) == expected
    link.restore(checkpoint)
    assert run(link) == expected
    wrong = _relay_link(transport_routes={("lead", "wing"): ("lead", "reserve", "wing")})
    before = wrong.snapshot()._state
    with pytest.raises(ValueError, match="owner_mismatch"):
        wrong.restore(checkpoint)
    assert wrong.snapshot()._state == before
    child.set_edge_available("relay", "wing", available=False, clock_s=0.2)
    link.require_route("lead", "wing")
    child.reset()
    assert child.transport_routes == link.transport_routes and child.pending == ()
    child.require_route("lead", "wing")
