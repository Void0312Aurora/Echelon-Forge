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
