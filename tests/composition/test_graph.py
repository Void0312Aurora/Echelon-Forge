from __future__ import annotations

from dataclasses import FrozenInstanceError
from itertools import permutations
from pathlib import Path
import subprocess
import sys

import pytest

from echelon_forge_sdk.composition.diagnostics import Diagnostic
from echelon_forge_sdk.composition.graph import DependencyEdge, cycle_witnesses, order_dependencies, rooted_cycle_witnesses


def test_empty_and_disconnected_graphs_use_unsigned_utf8_order() -> None:
    empty = order_dependencies([], [])
    assert empty.valid and empty.order == () and empty.residual == () and empty.issues == ()
    # E000/10000 deliberately differs from UTF-16 code-unit order.
    nodes = ["\U00010000", "z", "\ue000", "A", "é"]
    expected = ("A", "z", "é", "\ue000", "\U00010000")
    for declarations in (nodes, list(reversed(nodes))):
        report = order_dependencies(declarations, [])
        assert report.valid and report.order == expected and report.residual == ()


def test_newly_ready_nodes_participate_immediately_and_equal_edges_are_inert() -> None:
    nodes = ["z", "b", "a", "c"]
    edges = [DependencyEdge("a", "b"), DependencyEdge("b", "c")] * 2
    expected = ("a", "b", "c", "z")
    for declarations, dependencies in ((nodes, edges), (list(reversed(nodes)), list(reversed(edges)))):
        report = order_dependencies(declarations, dependencies)
        assert report.valid and report.order == expected and report.residual == ()


def test_exact_unicode_identities_are_not_normalized_or_case_folded() -> None:
    nodes = ["é", "e\u0301", "a", "A"]
    report = order_dependencies(nodes, [DependencyEdge("é", "e\u0301")])
    assert report.valid and report.order == ("A", "a", "é", "e\u0301")
    missing = order_dependencies(["é"], [DependencyEdge("e\u0301", "é")])
    assert not missing.valid
    assert missing.issues == (Diagnostic(
        "kernel.graph.unknown_endpoint", "$.edges[0].prerequisite", "e\u0301",
        "prerequisite is not a declared node",
    ),)


def test_tiny_graphs_agree_with_independent_exhaustive_total_order_constraints() -> None:
    # This oracle enumerates permutations and edge inequalities, not indegrees
    # or another ready-set traversal.
    possible = tuple(DependencyEdge(left, right) for left in "abc" for right in "abc" if left != right)
    for mask in range(1 << len(possible)):
        edges = [edge for bit, edge in enumerate(possible) if mask & (1 << bit)]
        expected = next((
            candidate for candidate in permutations("abc")
            if all(candidate.index(edge.prerequisite) < candidate.index(edge.dependent) for edge in edges)
        ), None)
        report = order_dependencies(["c", "a", "b"], edges)
        assert report.valid == (expected is not None), mask
        if expected is not None:
            assert report.order == expected and report.residual == (), mask
        else:
            assert report.residual and len(report.issues) == 1, mask
            assert report.issues[0].code == "kernel.graph.cycle", mask
        reordered = order_dependencies(["b", "a", "c"], list(reversed(edges)) + edges[:1])
        assert reordered == report, mask


def test_duplicate_nodes_reject_even_when_the_analysis_order_is_complete() -> None:
    report = order_dependencies(["b", "a", "b", "a"], [])
    assert not report.valid
    assert report.issues == (
        Diagnostic("kernel.graph.duplicate_node", "$.nodes[2]", "b", "node is already declared"),
        Diagnostic("kernel.graph.duplicate_node", "$.nodes[3]", "a", "node is already declared"),
    )
    assert report.order == ("a", "b") and report.residual == ()


def test_unknown_endpoints_retain_first_edge_ordinals_and_do_not_insert_nodes() -> None:
    report = order_dependencies(["b", "a"], [
        DependencyEdge("missing", "a"),
        DependencyEdge("a", "unknown"),
        DependencyEdge("missing", "unknown"),
        DependencyEdge("missing", "a"),
        DependencyEdge("a", "b"),
    ])
    assert not report.valid
    assert report.issues == (
        Diagnostic("kernel.graph.unknown_endpoint", "$.edges[0].prerequisite", "missing", "prerequisite is not a declared node"),
        Diagnostic("kernel.graph.unknown_endpoint", "$.edges[1].dependent", "unknown", "dependent is not a declared node"),
        Diagnostic("kernel.graph.unknown_endpoint", "$.edges[2].prerequisite", "missing", "prerequisite is not a declared node"),
        Diagnostic("kernel.graph.unknown_endpoint", "$.edges[2].dependent", "unknown", "dependent is not a declared node"),
    )
    assert report.order == ("a", "b") and report.residual == ()


@pytest.mark.parametrize("name", ["", "a\0b", "\ud800", "\udfff", "\ud800\udc00"])
def test_node_names_reject_empty_nul_and_non_scalar_text(name: str) -> None:
    report = order_dependencies(["valid", name], [])
    assert not report.valid and report.order == ("valid",) and report.residual == ()
    assert report.issues == (Diagnostic(
        "kernel.graph.invalid_node", "$.nodes[1]", name,
        "node must be nonempty UTF-8 without NUL",
    ),)


def test_scalar_boundaries_and_non_domain_names_remain_admitted() -> None:
    nodes = ["\U0010ffff", "\U00010000", "\uffff", "\ue000", "\ud7ff", "\u0080", "\x7f", " ", "\n"]
    report = order_dependencies(nodes, [])
    assert report.valid and report.order == tuple(reversed(nodes))


def test_self_cycle_residual_includes_downstream_dependents() -> None:
    report = order_dependencies(["tail", "self", "free"], [
        DependencyEdge("self", "self"), DependencyEdge("self", "tail"), DependencyEdge("self", "self"),
    ])
    assert not report.valid and report.order == ("free",) and report.residual == ("self", "tail")
    assert report.issues == (Diagnostic(
        "kernel.graph.cycle", "$.edges", "",
        "dependency cycle leaves positive-indegree residual nodes; the residual includes downstream blocked nodes",
    ),)


def test_cycle_residual_is_not_an_scc_and_excludes_ordered_ancestors() -> None:
    report = order_dependencies(["\U00010000", "b", "root", "a", "independent", "\ue000"], [
        DependencyEdge("root", "a"), DependencyEdge("a", "b"), DependencyEdge("b", "a"),
        DependencyEdge("b", "\U00010000"), DependencyEdge("b", "\ue000"),
    ])
    assert not report.valid and report.order == ("independent", "root")
    assert report.residual == ("a", "b", "\ue000", "\U00010000")
    assert len(report.issues) == 1 and report.issues[0].code == "kernel.graph.cycle"


def test_ingress_issues_and_cycle_are_reported_together_in_source_order() -> None:
    report = order_dependencies(["self", "self", ""], [DependencyEdge("other", "self"), DependencyEdge("self", "self")])
    assert not report.valid and report.order == () and report.residual == ("self",)
    assert [(issue.code, issue.path) for issue in report.issues] == [
        ("kernel.graph.duplicate_node", "$.nodes[1]"),
        ("kernel.graph.invalid_node", "$.nodes[2]"),
        ("kernel.graph.unknown_endpoint", "$.edges[0].prerequisite"),
        ("kernel.graph.cycle", "$.edges"),
    ]


def test_finite_iterables_are_consumed_without_mutating_input_or_recursing() -> None:
    nodes = [f"node{index:04}" for index in range(1500)]
    edges = [DependencyEdge(left, right) for left, right in zip(nodes, nodes[1:])]
    original_nodes, original_edges = nodes[:], edges[:]
    report = order_dependencies(iter(reversed(nodes)), iter(reversed(edges)))
    assert report.valid and report.order == tuple(nodes) and report.residual == ()
    assert nodes == original_nodes and edges == original_edges


def test_cycle_witnesses_preserve_selected_order_repeated_edges_and_prefix() -> None:
    edges = [
        DependencyEdge("root", "b"),
        DependencyEdge("b", "a"),
        DependencyEdge("a", "b"),
        DependencyEdge("a", "b"),
        DependencyEdge("a", "a"),
        DependencyEdge("b", "blocked"),
    ]
    assert cycle_witnesses(["root", "b", "a", "blocked"], edges) == (
        ("root", "b", "a", "b"),
        ("root", "b", "a", "b"),
        ("root", "b", "a", "a"),
    )
    assert cycle_witnesses(["root", "a", "b", "blocked"], [
        DependencyEdge("a", "b"), DependencyEdge("b", "a"),
    ]) == (("a", "b", "a"),)


def test_witness_existence_agrees_with_exhaustive_order_oracle() -> None:
    possible = tuple(DependencyEdge(left, right) for left in "abc" for right in "abc")
    for mask in range(1 << len(possible)):
        edges = [edge for bit, edge in enumerate(possible) if mask & (1 << bit)]
        exists_total_order = any(
            all(candidate.index(edge.prerequisite) < candidate.index(edge.dependent) for edge in edges)
            for candidate in permutations("abc")
        )
        witnesses = cycle_witnesses(["c", "a", "b"], edges)
        assert bool(witnesses) != exists_total_order, mask
        for witness in witnesses:
            assert witness[-1] in witness[:-1]
            assert all(DependencyEdge(left, right) in edges for left, right in zip(witness, witness[1:]))


def test_witness_walk_accepts_large_bound_python_graph() -> None:
    nodes = [f"node{index}" for index in range(1600)]
    edges = [DependencyEdge(left, right) for left, right in zip(nodes, nodes[1:])]
    assert cycle_witnesses(nodes, edges) == ()
    assert cycle_witnesses(nodes, [*edges, DependencyEdge(nodes[-1], nodes[-2])]) == (
        (*nodes, nodes[-2]),
    )
    with pytest.raises(KeyError, match="unknown"):
        cycle_witnesses(nodes, [DependencyEdge(nodes[0], "unknown")])


def test_rooted_witnesses_keep_shared_occurrence_paths_without_unreachable_cycles() -> None:
    nodes = ["root", "left", "right", "a", "b", "unrelated"]
    edges = [
        DependencyEdge("root", "left"), DependencyEdge("root", "right"),
        DependencyEdge("left", "a"), DependencyEdge("right", "b"),
        DependencyEdge("a", "b"), DependencyEdge("b", "a"),
        DependencyEdge("unrelated", "unrelated"),
    ]
    assert rooted_cycle_witnesses(nodes, edges, "root") == (
        ("root", "left", "a", "b", "a"),
        ("root", "right", "b", "a", "b"),
    )
    assert rooted_cycle_witnesses(nodes, edges, "unrelated") == (("unrelated", "unrelated"),)


def test_reports_are_immutable_analysis_snapshots() -> None:
    nodes = ["b", "a", "a"]
    report = order_dependencies(nodes, [])
    nodes.clear()
    assert report.order == ("a", "b") and not report.valid
    with pytest.raises(FrozenInstanceError):
        report.order = ()
    with pytest.raises(FrozenInstanceError):
        report.issues[0].subject = "changed"


def test_graph_imports_and_executes_source_only_with_stdlib(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    script = """
import importlib.abc
import sys
sys.path.insert(0, sys.argv[1])
class NoRuntime(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'ef_py', 'numpy', 'gymnasium', 'torch', 'stable_baselines3', 'jsonschema', 'tools'} or fullname == 'python.runtime_bootstrap':
            raise AssertionError('unexpected runtime import: ' + fullname)
sys.meta_path.insert(0, NoRuntime())
from echelon_forge_sdk.composition.graph import DependencyEdge, order_dependencies
import echelon_forge_sdk.composition.graph as graph
report = order_dependencies(['b', 'a'], [DependencyEdge('a', 'b')])
assert report.valid and report.order == ('a', 'b')
assert graph.__file__.startswith(sys.argv[1])
print('source-only graph passed')
"""
    result = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", script, str(root)], capture_output=True, text=True, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "source-only graph passed"
