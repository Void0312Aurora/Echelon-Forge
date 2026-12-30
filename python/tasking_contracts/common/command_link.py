"""Seeded opaque command delivery; domain payloads are never interpreted."""

from __future__ import annotations

from collections import Counter, deque
from collections.abc import Mapping
from dataclasses import dataclass, fields as dataclass_fields
from math import isclose, isfinite
from random import Random
from types import MappingProxyType
from typing import Any, Iterable
from weakref import WeakValueDictionary, ref


def _clock(value: Any, *, name: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"command-link {name} must be finite and non-negative") from exc
    if not isfinite(result) or result < 0.0:
        raise ValueError(f"command-link {name} must be finite and non-negative")
    return result


def command_is_due(deliver_at_s: float, clock_s: float) -> bool:
    """Shared delivery/submission boundary; expiry remains exact and separate."""
    return deliver_at_s <= clock_s or isclose(deliver_at_s, clock_s, rel_tol=0.0, abs_tol=1e-12)


def _payload_is_immutable(value: Any, seen: set[int] | None = None) -> bool:
    """Conservative payload closure; never serialize arbitrary model objects."""
    if value is None or type(value) in (str, bytes, int, float, bool):
        return True
    visited = set() if seen is None else seen
    if id(value) in visited:
        return True
    visited.add(id(value))
    if type(value) in (tuple, frozenset):
        return all(_payload_is_immutable(item, visited) for item in value)
    # A frozen dataclass's undecorated subclass may add mutable attributes even
    # though it inherits __dataclass_params__. Only admit the class's own
    # frozen declaration and its complete ordinary instance storage.
    params = vars(type(value)).get("__dataclass_params__")
    if params is not None and params.frozen:
        fields = {field.name for field in dataclass_fields(value)}
        for base in type(value).__mro__:
            slots = vars(base).get("__slots__", ())
            if isinstance(slots, str):
                slots = (slots,)
            # Dataclass fields describe only part of inherited instance storage.
            # Reject non-field slots, even if their current value looks benign.
            if set(slots) - fields - {"__dict__", "__weakref__"}:
                return False
        if set(vars(value) if hasattr(value, "__dict__") else ()) - set(fields):
            return False
        return all(
            _payload_is_immutable(getattr(value, name), visited)
            for name in fields
        )
    return False


# These values also appear in forked queues and retained histories. A frozen
# dataclass with a writable instance dictionary would let a sender reschedule
# an envelope after publication, or edit another receiver's receipt tail.
@dataclass(frozen=True, slots=True)
class CommandLinkEnvelope:
    sequence: int
    source_node_id: str
    target_node_id: str
    issued_clock_s: float
    deliver_at_s: float
    payload: Any
    expires_at_s: float | None = None


@dataclass(frozen=True, slots=True)
class CommandLinkReceipt:
    sequence: int
    source_node_id: str
    target_node_id: str
    clock_s: float
    outcome: str


@dataclass(frozen=True, slots=True)
class _CommandLinkState:
    """Exact in-process transport state, not a wire format or model codec."""

    node_ids: tuple[str, ...]
    command_edges: tuple[tuple[str, str], ...]
    transport_edges: tuple[tuple[str, str], ...]
    transport_routes: tuple[tuple[tuple[str, str], tuple[str, ...]], ...]
    unavailable_edges: tuple[tuple[str, str], ...]
    seed: int
    random_state: object
    active_node_ids: tuple[str, ...]
    pending: tuple[CommandLinkEnvelope, ...]
    receipts: tuple[CommandLinkReceipt, ...]
    counts: tuple[tuple[str, int], ...]
    sequence: int
    last_clock_s: float


class CommandLinkCheckpoint:
    """Opaque process-local transport history, not a serialized grant or model.

    Only a link issues a checkpoint. It captures queue/RNG/lifetime state, not
    any external role or command authority. Restore always uses current owner
    topology and downstream command admission.
    """

    __slots__ = ("_state",)

    def __init__(self):
        raise TypeError("command_link.checkpoint_owner_issued")

    @classmethod
    def _issue(cls, state):
        checkpoint = object.__new__(cls)
        object.__setattr__(checkpoint, "_state", state)
        return checkpoint

    def __setattr__(self, name, value):
        raise AttributeError("command_link.checkpoint_immutable")

    def __copy__(self):
        raise TypeError("command_link.checkpoint_not_transferable")

    def __deepcopy__(self, memo):
        raise TypeError("command_link.checkpoint_not_transferable")

    def __reduce_ex__(self, protocol):
        raise TypeError("command_link.checkpoint_not_transferable")


class CommandLinkEdgeWriter:
    """Ephemeral exclusive availability scope, not transport history or rights.

    Only the link owner issues a writer. It holds no owner alive; close or loss
    of its last reference releases the reservation without changing availability.
    Reset/restore/close retire every writer, including when values are unchanged.
    """

    __slots__ = ("_owner", "_epoch", "_writer_id", "_edges", "_closed", "__weakref__")

    def __init__(self):
        raise TypeError("command_link.edge_writer_owner_issued")

    @classmethod
    def _issue(cls, owner, writer_id, edges):
        writer = object.__new__(cls)
        for name, value in (("_owner", ref(owner)), ("_epoch", owner._availability_epoch),
                            ("_writer_id", writer_id), ("_edges", edges), ("_closed", False)):
            object.__setattr__(writer, name, value)
        return writer

    @property
    def writer_id(self) -> str:
        return self._writer_id

    @property
    def edges(self) -> tuple[tuple[str, str], ...]:
        return self._edges

    def close(self) -> None:
        owner = self._owner()
        if owner is not None:
            owner._release_edge_writer(self)
        object.__setattr__(self, "_closed", True)

    def __setattr__(self, name, value):
        raise AttributeError("command_link.edge_writer_immutable")

    def __copy__(self):
        raise TypeError("command_link.edge_writer_not_transferable")

    def __deepcopy__(self, memo):
        raise TypeError("command_link.edge_writer_not_transferable")

    def __reduce_ex__(self, protocol):
        raise TypeError("command_link.edge_writer_not_transferable")


class ScriptedCommandLink:
    """Deliver declared transport edges, with optional loss and finite lifetimes.

    Defaults preserve the lossless delayed-delivery behavior. Receipts retain
    the latest 256 events; counters retain totals until reset. Payload ownership
    stays with the caller, which must supply immutable snapshots. The legacy
    default uses command_edges as direct topology; explicit transport_edges
    grants no command or information authority. Optional transport_routes select
    fixed simple relay paths over declared direct edges, never path search. One
    end-to-end queue/delay/drop/TTL applies; there is no per-hop packet model.
    """

    # Exact composed owners add their own fields to this set. Writer scopes
    # and the live epoch are deliberately absent from _CommandLinkState.
    _continuation_fields = frozenset({
        "_node_ids", "_active_node_ids", "_command_edges", "_transport_edges", "_transport_routes",
        "_legacy_edge_error", "_unavailable_edges", "_seed", "_rng", "_pending",
        "_receipts", "_counts", "_sequence", "_last_clock_s", "_closed",
        "_availability_epoch", "_edge_writers",
    })

    def __init__(
        self,
        *,
        active_node_ids: Iterable[str],
        command_edges: Iterable[tuple[str, str]],
        transport_edges: Iterable[tuple[str, str]] | None = None,
        transport_routes: Mapping[tuple[str, str], tuple[str, ...]] | None = None,
        seed: int = 0,
    ) -> None:
        nodes = tuple(str(value).strip() for value in active_node_ids)
        if not nodes or any(not node for node in nodes) or len(set(nodes)) != len(nodes):
            raise ValueError("command link requires unique non-empty active graph nodes")
        self._node_ids = frozenset(nodes)
        self._active_node_ids = set(nodes)
        self._command_edges = frozenset(command_edges)
        if any(
            source not in self._node_ids or target not in self._node_ids
            for source, target in self._command_edges
        ):
            raise ValueError("command-link edge references unknown graph nodes")
        self._transport_edges = frozenset(
            self._command_edges if transport_edges is None else transport_edges
        )
        if any(
            source not in self._node_ids or target not in self._node_ids
            for source, target in self._transport_edges
        ):
            raise ValueError("transport-link edge references unknown graph nodes")
        routes = {} if transport_routes is None else dict(transport_routes)
        for edge, path in routes.items():
            if (type(edge) is not tuple or len(edge) != 2 or any(type(node) is not str for node in edge)
                    or type(path) is not tuple or len(path) < 3 or any(type(node) is not str for node in path)
                    or len(set(path)) != len(path) or not set(path).issubset(self._node_ids)
                    or (path[0], path[-1]) != edge):
                raise ValueError("command_link.explicit_simple_relay_path_required")
            if edge in self._transport_edges:
                raise ValueError("command_link.relay_route_overlaps_direct_edge")
            if any(hop not in self._transport_edges for hop in zip(path, path[1:])):
                raise ValueError("command_link.relay_hop_not_declared")
        self._transport_routes = routes
        self._legacy_edge_error = transport_edges is None
        self._unavailable_edges: set[tuple[str, str]] = set()
        self._seed = int(seed)
        self._rng = Random(self._seed)
        self._pending: list[CommandLinkEnvelope] = []
        self._receipts: deque[CommandLinkReceipt] = deque(maxlen=256)
        self._counts: Counter[str] = Counter()
        self._sequence = 0
        self._last_clock_s = 0.0
        self._closed = False
        self._availability_epoch = object()
        self._edge_writers: WeakValueDictionary[tuple[str, str], CommandLinkEdgeWriter] = WeakValueDictionary()

    @property
    def pending(self) -> tuple[CommandLinkEnvelope, ...]:
        return tuple(self._pending)

    @property
    def receipts(self) -> tuple[CommandLinkReceipt, ...]:
        return tuple(self._receipts)

    @property
    def counts(self) -> dict[str, int]:
        return dict(self._counts)

    @property
    def transport_routes(self) -> Mapping[tuple[str, str], tuple[str, ...]]:
        """Detached fixed-path topology, not command rights or delivery proof."""
        return MappingProxyType(dict(self._transport_routes))

    def _record(self, envelope: CommandLinkEnvelope, *, clock_s: float, outcome: str) -> None:
        self._receipts.append(
            CommandLinkReceipt(
                envelope.sequence,
                envelope.source_node_id,
                envelope.target_node_id,
                clock_s,
                outcome,
            )
        )
        self._counts[outcome] += 1

    def _advance_clock(self, clock_s: float) -> float:
        self._require_open()
        now = _clock(clock_s, name="clock_s")
        if now < self._last_clock_s:
            raise ValueError("command-link clock moved backwards")
        self._last_clock_s = now
        return now

    def _delivery_cursor(self, *, clock_s: float, diagnostic="command_link.ahead_of_consumer"):
        """Local consumption boundary, excluding host sends and availability changes."""
        self._require_open()
        if not 0 <= self._last_clock_s <= clock_s:
            raise RuntimeError(diagnostic)
        return self._availability_epoch, self._counts["delivered"], self._counts["expired"]

    def send(
        self,
        *,
        source_node_id: str,
        target_node_id: str,
        payload: Any,
        clock_s: float,
        delay_s: float = 0.0,
        ttl_s: float | None = None,
        drop_prob: float = 0.0,
    ) -> CommandLinkEnvelope:
        self._require_open()
        now = _clock(clock_s, name="clock_s")
        delay = _clock(delay_s, name="delay_s")
        probability = _clock(drop_prob, name="drop_prob")
        if probability > 1.0:
            raise ValueError("command-link drop_prob must be in [0, 1]")
        lifetime = None if ttl_s is None else _clock(ttl_s, name="ttl_s")
        if lifetime is not None and lifetime <= 0.0:
            raise ValueError("command-link ttl_s must be positive")
        deliver_at = _clock(now + delay, name="deliver_at_s")
        expires_at = None if lifetime is None else _clock(now + lifetime, name="expires_at_s")
        source, target = str(source_node_id).strip(), str(target_node_id).strip()
        self.require_route(source, target)
        self._advance_clock(now)
        self._sequence += 1
        envelope = CommandLinkEnvelope(
            self._sequence, source, target, now, deliver_at, payload, expires_at
        )
        if probability > 0.0 and self._rng.random() < probability:
            self._record(envelope, clock_s=now, outcome="dropped")
        else:
            self._pending.append(envelope)
            self._record(envelope, clock_s=now, outcome="queued")
        return envelope

    def deliver(self, *, clock_s: float) -> tuple[CommandLinkEnvelope, ...]:
        now = self._advance_clock(clock_s)
        due: list[CommandLinkEnvelope] = []
        remaining: list[CommandLinkEnvelope] = []
        for item in self._pending:
            # Expiration wins at the exact boundary, including before a delay
            # has elapsed. No expired command reaches the domain consumer.
            if item.expires_at_s is not None and now >= item.expires_at_s:
                self._record(item, clock_s=now, outcome="expired")
            elif command_is_due(item.deliver_at_s, now):
                due.append(item)
            else:
                remaining.append(item)
        self._pending = remaining
        due.sort(key=lambda item: (item.deliver_at_s, item.sequence))
        for item in due:
            self._record(item, clock_s=now, outcome="delivered")
        return tuple(due)

    def set_node_available(self, node_id: str, *, available: bool, clock_s: float) -> None:
        node = str(node_id).strip()
        if node not in self._node_ids:
            raise KeyError(f"command-link unknown graph node: {node!r}")
        now = self._advance_clock(clock_s)
        if available:
            self._active_node_ids.add(node)
            return
        self._active_node_ids.discard(node)
        remaining = []
        for item in self._pending:
            if node in self._route_nodes(item.source_node_id, item.target_node_id):
                self._record(item, clock_s=now, outcome="cancelled")
            else:
                remaining.append(item)
        self._pending = remaining

    def reset(self, *, seed: int | None = None) -> None:
        self._require_open()
        if seed is not None:
            self._seed = int(seed)
        self._rng.seed(self._seed)
        self._active_node_ids = set(self._node_ids)
        self._unavailable_edges.clear()
        self._pending.clear()
        self._receipts.clear()
        self._counts.clear()
        self._sequence = 0
        self._last_clock_s = 0.0
        self._retire_edge_writers()

    def close(self) -> None:
        self._pending.clear()
        self._closed = True
        self._retire_edge_writers()

    def bind_edge_availability_writer(
        self, writer_id: str, edges: Iterable[tuple[str, str]],
    ) -> CommandLinkEdgeWriter:
        """Reserve explicit directed edges; overlap rejects, never arbitrates.

        This trusted setup operation grants only availability publication on its
        exact set. It grants no send/read/command/information or topology rights.
        Calls, like the rest of this owner, must be externally serialized.
        """
        self._require_open()
        if type(writer_id) is not str or not writer_id.strip():
            raise ValueError("command_link.edge_writer_label_required")
        selected = tuple(edges)
        if not selected or any(
            type(edge) is not tuple or len(edge) != 2 or any(type(node) is not str for node in edge)
            for edge in selected
        ) or len(set(selected)) != len(selected):
            raise ValueError("command_link.edge_writer_explicit_unique_edges_required")
        for edge in selected:
            self.require_declared_transport_edge(*edge)
        self._require_open()
        if any(edge in self._edge_writers for edge in selected):
            raise ValueError("command_link.edge_writer_overlap")
        writer = CommandLinkEdgeWriter._issue(self, writer_id, tuple(sorted(selected)))
        staged = WeakValueDictionary(self._edge_writers)
        for edge in selected:
            staged[edge] = writer
        self._edge_writers = staged
        return writer

    def _require_edge_writer(self, writer: CommandLinkEdgeWriter) -> None:
        self._require_open()
        if (type(writer) is not CommandLinkEdgeWriter or writer._closed
                or writer._owner() is not self or writer._epoch is not self._availability_epoch
                or not writer.edges
                or any(self._edge_writers.get(edge) is not writer for edge in writer.edges)):
            raise ValueError("command_link.edge_writer_not_current")

    def _release_edge_writer(self, writer: CommandLinkEdgeWriter) -> None:
        for edge in writer.edges:
            if self._edge_writers.get(edge) is writer:
                del self._edge_writers[edge]

    def _retire_edge_writers(self) -> None:
        self._availability_epoch = object()
        self._edge_writers.clear()

    def commit_edge_availability(
        self, writer: CommandLinkEdgeWriter, *,
        availability_by_edge: Mapping[tuple[str, str], bool], clock_s: float,
    ) -> None:
        """Validate the entire reserved set before one owner publication.

        Invalid input/clock/authority leaves queue, receipts, counts and all edges
        unchanged and retains a current writer for correction. Successful commits
        retain the binding for the next refresh; it is not a one-shot command.
        """
        self._require_edge_writer(writer)
        candidate = dict(availability_by_edge)
        if (any(type(edge) is not tuple or len(edge) != 2 or any(type(node) is not str for node in edge)
                for edge in candidate) or set(candidate) != set(writer.edges)):
            raise ValueError("command_link.edge_writer_scope_mismatch")
        if any(type(value) is not bool for value in candidate.values()):
            raise TypeError("command-link availability must be boolean")
        now = _clock(clock_s, name="clock_s")
        # A caller mapping/clock conversion may execute code. Recheck the live
        # binding after all such input work; publication below calls no adapters.
        self._require_edge_writer(writer)
        self._publish_edge_availability(candidate, now)

    def _publish_edge_availability(self, candidate, now) -> None:
        if now < self._last_clock_s:
            raise ValueError("command-link clock moved backwards")
        unavailable = self._unavailable_edges.copy()
        for edge, available in candidate.items():
            if available:
                unavailable.discard(edge)
            else:
                unavailable.add(edge)
        remaining, receipts, counts = [], deque(self._receipts, maxlen=256), self._counts.copy()
        for item in self._pending:
            edge = (item.source_node_id, item.target_node_id)
            path = self._route_nodes(*edge)
            if any(hop in candidate and not candidate[hop] for hop in zip(path, path[1:])):
                receipts.append(CommandLinkReceipt(item.sequence, *edge, now, "cancelled"))
                counts["cancelled"] += 1
            else:
                remaining.append(item)
        # All validation and allocation precedes the final scalar/reference swap.
        self._unavailable_edges, self._pending = unavailable, remaining
        self._receipts, self._counts, self._last_clock_s = receipts, counts, now

    def set_edge_available(self, source: str, target: str, *, available: bool, clock_s: float) -> None:
        """Change direct transport availability, never graph command authority.

        Loss cancels existing queued traffic on that edge. Recovery does not
        replay cancelled packets or alter unrelated endpoint/edge state.
        """
        self.require_declared_transport_edge(source, target)
        edge = (source, target)
        if type(available) is not bool:
            raise TypeError("command-link availability must be boolean")
        now = _clock(clock_s, name="clock_s")
        self._require_open()
        if edge in self._edge_writers:
            raise ValueError("command_link.edge_writer_overlap")
        self._publish_edge_availability({edge: available}, now)

    def snapshot(self) -> CommandLinkCheckpoint:
        """Capture queue/RNG/availability; mutable payloads are unsupported."""
        self._require_open()
        if any(not _payload_is_immutable(item.payload) for item in self._pending):
            raise TypeError("command_link.state_transfer_mutable_payload_unsupported")
        return CommandLinkCheckpoint._issue(_CommandLinkState(
            tuple(sorted(self._node_ids)), tuple(sorted(self._command_edges)),
            tuple(sorted(self._transport_edges)), tuple(sorted(self._transport_routes.items())),
            tuple(sorted(self._unavailable_edges)), self._seed, self._rng.getstate(),
            tuple(sorted(self._active_node_ids)), tuple(self._pending),
            tuple(self._receipts), tuple(sorted(self._counts.items())),
            self._sequence, self._last_clock_s,
        ))

    def restore(self, checkpoint: CommandLinkCheckpoint) -> None:
        """Restore only an exact compatible transport owner's state."""
        self._require_open()
        if type(checkpoint) is not CommandLinkCheckpoint or not isinstance(checkpoint._state, _CommandLinkState):
            raise TypeError("command_link.state_transfer_snapshot_kind")
        state = checkpoint._state
        if (
            state.node_ids != tuple(sorted(self._node_ids))
            or state.command_edges != tuple(sorted(self._command_edges))
            or state.transport_edges != tuple(sorted(self._transport_edges))
            or state.transport_routes != tuple(sorted(self._transport_routes.items()))
        ):
            raise ValueError("command_link.state_transfer_owner_mismatch")
        if any(not _payload_is_immutable(item.payload) for item in state.pending):
            raise TypeError("command_link.state_transfer_mutable_payload_unsupported")
        staged_rng = Random()
        staged_rng.setstate(state.random_state)
        self._seed = state.seed
        self._rng = staged_rng
        self._active_node_ids = set(state.active_node_ids)
        self._unavailable_edges = set(state.unavailable_edges)
        self._pending = list(state.pending)
        self._receipts = deque(state.receipts, maxlen=256)
        self._counts = Counter(dict(state.counts))
        self._sequence = state.sequence
        self._last_clock_s = state.last_clock_s
        self._retire_edge_writers()

    def fork(self) -> "ScriptedCommandLink":
        """Create an independent link owner with identical future RNG/queue."""
        state = self.snapshot()
        clone = ScriptedCommandLink(
            active_node_ids=self._node_ids, command_edges=self._command_edges,
            transport_edges=self._transport_edges, transport_routes=self._transport_routes, seed=self._seed,
        )
        clone.restore(state)
        clone._legacy_edge_error = self._legacy_edge_error
        return clone

    def _require_open(self) -> None:
        if self._closed:
            raise RuntimeError("command link is closed")

    def _route_nodes(self, source_node_id: str, target_node_id: str) -> tuple[str, ...]:
        """Resolve only explicit fixed topology; no transitive route discovery."""
        self._require_open()
        edge = (source_node_id, target_node_id)
        path = self._transport_routes.get(edge)
        if path is not None:
            return path
        self.require_declared_transport_edge(*edge)
        return edge

    def require_route(self, source_node_id: str, target_node_id: str) -> None:
        """Check every selected hop/endpoint, never confer a command grant."""
        self._require_open()
        if source_node_id not in self._active_node_ids or target_node_id not in self._active_node_ids:
            raise KeyError("command-link source and target must be active graph nodes")
        path = self._route_nodes(source_node_id, target_node_id)
        if any(node not in self._active_node_ids for node in path):
            raise KeyError("command-link source and target must be active graph nodes")
        if any(hop in self._unavailable_edges for hop in zip(path, path[1:])):
            raise ValueError("command-link transport edge is unavailable")

    def require_declared_transport_edge(self, source_node_id: str, target_node_id: str) -> None:
        """Check topology only, including an edge that is currently unavailable.

        A host-driven availability adapter can bind a declared edge without
        recovering it or granting command/information rights.
        """
        self._require_open()
        edge = (source_node_id, target_node_id)
        if edge not in self._transport_edges:
            edge_kind = "command" if self._legacy_edge_error else "transport"
            raise ValueError(f"command-link rejects undeclared {edge_kind} edge: {source_node_id!r} -> {target_node_id!r}")


__all__ = ["CommandLinkEnvelope", "CommandLinkReceipt", "CommandLinkCheckpoint", "CommandLinkEdgeWriter", "ScriptedCommandLink", "command_is_due"]
