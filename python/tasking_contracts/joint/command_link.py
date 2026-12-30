"""Graph-scoped compatibility adapter for the shared opaque command link."""

from __future__ import annotations

from typing import Iterable, Mapping

from ..common.command_link import CommandLinkEnvelope, ScriptedCommandLink, command_is_due
from .coordination import ScriptedJointCoordinationIntent, ScriptedJointTaskGraph


JointCommandLinkEnvelope = CommandLinkEnvelope


def matches_joint_delivery(graph: ScriptedJointTaskGraph, envelope: CommandLinkEnvelope) -> bool:
    """Bind a typed Joint action to its original transport coordinates.

    A shared opaque link may also carry domain payloads which are checked by
    their own consumers. Delivery by itself never validates a Joint intent.
    """
    intent = envelope.payload
    if not isinstance(intent, ScriptedJointCoordinationIntent):
        return True
    return (graph.matches_intent(intent) and intent.producer_id == envelope.source_node_id
            and envelope.target_node_id in intent.target_node_ids
            and len(set(intent.target_node_ids)) == len(intent.target_node_ids)
            and command_is_due(intent.clock_s, envelope.issued_clock_s))


class ScriptedJointCommandLink(ScriptedCommandLink):
    _continuation_fields = ScriptedCommandLink._continuation_fields | {"graph"}

    def __init__(self, graph: ScriptedJointTaskGraph, *, seed: int = 0,
                 transport_edges: Iterable[tuple[str, str]] | None = None,
                 transport_routes: Mapping[tuple[str, str], tuple[str, ...]] | None = None) -> None:
        if type(graph) is not ScriptedJointTaskGraph:
            raise TypeError("joint command link requires ScriptedJointTaskGraph")
        self.graph = graph
        super().__init__(
            active_node_ids=graph.active_node_ids(),
            command_edges=(
                (source, target)
                for source in graph.active_node_ids()
                for target in graph.command_target_ids(source)
            ),
            transport_edges=transport_edges,
            transport_routes=transport_routes,
            seed=seed,
        )

    def _consumer_cursor(self, *, clock_s: float, episode_seed: int):
        """Observe progress owned by the composed recipient, not external senders.

        Host sends, drop draws and route availability changes are allowed between
        polls. Only delivery removes due/expired messages for consumption. The
        live epoch also changes on reset/restore, even with identical values.
        """
        self._require_open()
        if self._seed != episode_seed:
            raise ValueError("joint.command_link.episode_seed_mismatch")
        return self._delivery_cursor(clock_s=clock_s, diagnostic="joint.command_link.ahead_of_consumer")

    def fork(self) -> "ScriptedJointCommandLink":
        state = self.snapshot()
        clone = ScriptedJointCommandLink(self.graph, seed=self._seed, transport_edges=self._transport_edges,
                                        transport_routes=self._transport_routes)
        clone.restore(state)
        clone._legacy_edge_error = self._legacy_edge_error
        return clone


__all__ = ["JointCommandLinkEnvelope", "ScriptedJointCommandLink"]
