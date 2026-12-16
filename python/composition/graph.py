"""Finite dependency analysis, independent of domain edge legality and identity.

The order is prerequisite-first with unsigned UTF-8 byte lexical ties. On an
invalid report it is analysis only, never a usable complete execution order.
Residual nodes include cycles and their blocked dependents, not just an SCC.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from heapq import heapify, heappop, heappush

from .diagnostics import Diagnostic


@dataclass(frozen=True)
class DependencyEdge:
    prerequisite: str
    dependent: str


@dataclass(frozen=True)
class DagReport:
    order: tuple[str, ...] = ()
    residual: tuple[str, ...] = ()
    issues: tuple[Diagnostic, ...] = ()

    @property
    def valid(self) -> bool:
        return not self.issues


def order_dependencies(nodes: Iterable[str], edges: Iterable[DependencyEdge]) -> DagReport:
    """Analyze exact node/edge identities; reject duplicate or invalid nodes.

    Unknown endpoints are explicit issues at the first occurrence of an edge;
    equal edges are inert. No normalization, endpoint insertion or domain policy
    is applied. Issue paths preserve input ordinals, as in the native contract.
    """
    issues: list[Diagnostic] = []
    successors: dict[str, set[str]] = {}
    indegree: dict[str, int] = {}
    encoded_nodes: dict[str, bytes] = {}
    for ordinal, node in enumerate(nodes):
        path = f"$.nodes[{ordinal}]"
        try:
            encoded = node.encode("utf-8")
        except UnicodeEncodeError:
            encoded = b""
        if not encoded or b"\0" in encoded:
            issues.append(Diagnostic(
                "kernel.graph.invalid_node", path, node,
                "node must be nonempty UTF-8 without NUL",
            ))
            continue
        if node in indegree:
            issues.append(Diagnostic(
                "kernel.graph.duplicate_node", path, node, "node is already declared",
            ))
            continue
        encoded_nodes[node] = encoded
        indegree[node] = 0
        successors[node] = set()

    seen_edges: set[DependencyEdge] = set()
    for ordinal, edge in enumerate(edges):
        if edge in seen_edges:
            continue
        seen_edges.add(edge)
        path = f"$.edges[{ordinal}]"
        source_known = edge.prerequisite in successors
        target_known = edge.dependent in indegree
        if not source_known:
            issues.append(Diagnostic(
                "kernel.graph.unknown_endpoint", path + ".prerequisite", edge.prerequisite,
                "prerequisite is not a declared node",
            ))
        if not target_known:
            issues.append(Diagnostic(
                "kernel.graph.unknown_endpoint", path + ".dependent", edge.dependent,
                "dependent is not a declared node",
            ))
        if not source_known or not target_known:
            continue
        successors[edge.prerequisite].add(edge.dependent)
        indegree[edge.dependent] += 1

    ready = [(encoded_nodes[node], node) for node, degree in indegree.items() if degree == 0]
    heapify(ready)
    order: list[str] = []
    while ready:
        _, node = heappop(ready)
        order.append(node)
        for successor in sorted(successors[node], key=encoded_nodes.__getitem__):
            indegree[successor] -= 1
            if indegree[successor] == 0:
                heappush(ready, (encoded_nodes[successor], successor))
    residual = tuple(sorted(
        (node for node, degree in indegree.items() if degree > 0),
        key=encoded_nodes.__getitem__,
    ))
    if residual:
        issues.append(Diagnostic(
            "kernel.graph.cycle", "$.edges", "",
            "dependency cycle leaves positive-indegree residual nodes; "
            "the residual includes downstream blocked nodes",
        ))
    return DagReport(tuple(order), residual, tuple(issues))
