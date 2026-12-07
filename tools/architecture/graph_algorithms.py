"""Shared cycle detection for source-only dependency audits."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Protocol


class DirectedEdge(Protocol):
  @property
  def source(self) -> str: ...

  @property
  def target(self) -> str: ...


def strongly_connected_components(edges: Iterable[DirectedEdge]) -> list[list[str]]:
  graph: dict[str, set[str]] = defaultdict(set)
  for edge in edges:
    graph[edge.source].add(edge.target)
  indices: dict[str, int] = {}
  lowlinks: dict[str, int] = {}
  stack: list[str] = []
  active: set[str] = set()
  components: list[list[str]] = []
  index = 0

  def visit(node: str) -> None:
    nonlocal index
    indices[node] = lowlinks[node] = index
    index += 1
    stack.append(node)
    active.add(node)
    for target in sorted(graph[node]):
      if target not in indices:
        visit(target)
        lowlinks[node] = min(lowlinks[node], lowlinks[target])
      elif target in active:
        lowlinks[node] = min(lowlinks[node], indices[target])
    if lowlinks[node] == indices[node]:
      component: list[str] = []
      while True:
        member = stack.pop()
        active.remove(member)
        component.append(member)
        if member == node:
          break
      if len(component) > 1:
        components.append(sorted(component))

  for node in sorted(graph):
    if node not in indices:
      visit(node)
  return sorted(components)
