"""Shared cycle detection for source-only dependency audits."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator
from typing import Protocol


class DirectedEdge(Protocol):
  @property
  def source(self) -> str: ...

  @property
  def target(self) -> str: ...


def strongly_connected_components(edges: Iterable[DirectedEdge]) -> list[list[str]]:
  """Report deterministic multi-node SCCs without recursive DFS.

  Keep the existing audit semantics: duplicate edges and singleton self
  edges do not constitute a multi-module/file/target cycle.
  """
  graph: dict[str, set[str]] = defaultdict(set)
  reverse: dict[str, set[str]] = defaultdict(set)
  for edge in edges:
    graph[edge.source].add(edge.target)
    reverse[edge.target].add(edge.source)

  # Iteratively compute DFS finish order on the original graph. Using
  # successor iterators keeps stack space proportional to traversal depth and
  # avoids the Python recursion limit on long but otherwise ordinary chains.
  visited: set[str] = set()
  finished: list[str] = []
  for start in sorted(graph.keys() | reverse.keys()):
    if start in visited:
      continue
    visited.add(start)
    frames: list[tuple[str, Iterator[str]]] = [(start, iter(sorted(graph.get(start, ()))))]
    while frames:
      node, successors = frames[-1]
      target = next(successors, None)
      if target is None:
        finished.append(node)
        frames.pop()
      elif target not in visited:
        visited.add(target)
        frames.append((target, iter(sorted(graph.get(target, ())))))

  # Each reverse traversal in decreasing finish order yields exactly one SCC.
  # Sort members and components as before, independent of input edge order.
  assigned: set[str] = set()
  components: list[list[str]] = []
  for start in reversed(finished):
    if start in assigned:
      continue
    assigned.add(start)
    pending = [start]
    component: list[str] = []
    while pending:
      node = pending.pop()
      component.append(node)
      for predecessor in reverse.get(node, ()):
        if predecessor not in assigned:
          assigned.add(predecessor)
          pending.append(predecessor)
    if len(component) > 1:
      components.append(sorted(component))
  return sorted(components)
