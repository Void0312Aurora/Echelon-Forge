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


def cycle_witnesses(
    nodes: Iterable[str], edges: Iterable[DependencyEdge],
) -> tuple[tuple[str, ...], ...]:
    """Find deterministic back-edge witnesses in selected, already-bound edges.

    Nodes and outgoing edges are traversed in caller order, including repeated
    edges. A witness is the full active path followed by the repeated node,
    not a minimal cycle, SCC, execution order or set of all possible cycles.
    Endpoints must belong to the supplied nodes; callers bind them first and
    select edge eligibility. Python-only node spellings are preserved.
    """
    return _cycle_witnesses(nodes, edges, root=None)


def rooted_cycle_witnesses(
    nodes: Iterable[str], edges: Iterable[DependencyEdge], root: str,
) -> tuple[tuple[str, ...], ...]:
    """Report repeated logical nodes on each path reachable from one root.

    Unlike the graph-wide back-edge operation, completed nodes may be entered
    again from another path. This bounded operation models the cycle facts
    needed by per-occurrence Force expansion; it does not expand entities or
    supply a domain visitor. Only paths reachable from root are examined and
    the active path is never extended through a repeated node.
    """
    return _cycle_witnesses(nodes, edges, root=root)


def _cycle_witnesses(
    nodes: Iterable[str], edges: Iterable[DependencyEdge], *, root: str | None,
) -> tuple[tuple[str, ...], ...]:
    adjacency: dict[str, list[str]] = {node: [] for node in nodes}
    for edge in edges:
        if edge.dependent not in adjacency:
            raise KeyError(edge.dependent)
        adjacency[edge.prerequisite].append(edge.dependent)
    visited: set[str] = set()
    active: set[str] = set()
    path: list[str] = []
    result: list[tuple[str, ...]] = []
    roots = adjacency if root is None else (root,)
    for node in roots:
        if node in visited:
            continue
        path.append(node)
        active.add(node)
        stack = [iter(adjacency[node])]
        while stack:
            try:
                child = next(stack[-1])
            except StopIteration:
                finished = path.pop()
                active.remove(finished)
                if root is None:
                    visited.add(finished)
                stack.pop()
                continue
            if child in active:
                result.append((*path, child))
            elif child not in visited:
                path.append(child)
                active.add(child)
                stack.append(iter(adjacency[child]))
    return tuple(result)
