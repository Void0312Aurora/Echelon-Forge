#!/usr/bin/env python3
"""Reproducible source dependency inventory for the maintained code tree.

The inventory records source-level imports/includes and syntactic project
CMake links. It also reports unresolved literal dynamic internal imports
separately (including deliberately failing test probes). Direct importlib
aliases and relative names with a statically known package are recognized.
This is not Python data-flow analysis: computed names/packages, ambiguous
alias rebindings, reflective calls, explicit relative __import__ globals,
preprocessor branches and evaluated CMake configuration remain outside it.
"""

from __future__ import annotations

import argparse
import ast
import json
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from tools.architecture import cmake_target_graph, cpp_include_graph
from tools.architecture.graph_algorithms import (
  strongly_connected_components as _strongly_connected_components,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
PYTHON_ROOTS = ("echelon_forge_sdk", "python", "gym_envs", "_world_model_train_impl", "tests", "tools", "examples", "scripts")
PYTHON_ENTRYPOINTS = ("train.py", "evaluate.py", "world_model_train.py")
# Imports of these owned library namespaces must resolve statically. Keep
# routing for literal dynamic imports across all PYTHON_ROOTS unchanged.
_STRICT_IMPORT_ROOTS = frozenset({"echelon_forge_sdk", "python", "gym_envs"})


def _strict_import_root(spelling: str) -> bool:
  return spelling.partition(".")[0] in _STRICT_IMPORT_ROOTS



@dataclass(frozen=True, order=True)
class DependencyEdge:
  kind: str
  source: str
  target: str
  path: str
  line: int
  scope: str = "module"

  def identity(self) -> tuple[str, str, str]:
    return self.kind, self.source, self.target


@dataclass(frozen=True)
class Inventory:
  python_modules: dict[str, str]
  python_edges: tuple[DependencyEdge, ...]
  cpp_files: tuple[str, ...]
  cpp_edges: tuple[DependencyEdge, ...]
  cmake_edges: tuple[cmake_target_graph.CMakeTargetEdge, ...]
  unresolved_python_imports: tuple[dict[str, object], ...]
  unresolved_dynamic_python_imports: tuple[dict[str, object], ...] = ()


def _python_files(root: Path) -> list[Path]:
  files = [path for name in PYTHON_ROOTS for path in (root / name).rglob("*.py")]
  files.extend(root / name for name in PYTHON_ENTRYPOINTS if (root / name).is_file())
  return sorted(path for path in files if "__pycache__" not in path.parts)


def _module_name(path: Path, root: Path) -> str:
  parts = list(path.relative_to(root).with_suffix("").parts)
  if parts[-1] == "__init__":
    parts.pop()
  return ".".join(parts)


def _absolute_from_base(source: str, source_is_package: bool, level: int, module: str | None) -> str:
  if level == 0:
    return module or ""
  package = source.split(".") if source_is_package else source.split(".")[:-1]
  if level > len(package):
    return ""
  prefix = package[: len(package) - level + 1]
  return ".".join([*prefix, *([module] if module else [])])


class _ImportBindings(ast.NodeVisitor):
  """Collect unambiguous syntactic import bindings in one lexical scope.

  Nested scopes own their bindings. Rebinding a name within this scope is
  deliberately not resolved via speculative execution order.
  """

  def __init__(self, parameters: ast.arguments | None = None):
    self.names: dict[str, set[str]] = {}
    if parameters is not None:
      for arg in (*parameters.posonlyargs, *parameters.args, *parameters.kwonlyargs,
                  parameters.vararg, parameters.kwarg):
        if arg is not None:
          self._bind(arg.arg, "other")

  def _bind(self, name: str, kind: str) -> None:
    self.names.setdefault(name, set()).add(kind)

  def visit_Import(self, node: ast.Import) -> None:
    for alias in node.names:
      root = alias.name.split(".")[0]
      imports_root = alias.name == "importlib" or (alias.asname is None and root == "importlib")
      self._bind(alias.asname or root, "importlib" if imports_root else "other")

  def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
    for alias in node.names:
      self._bind(alias.asname or alias.name,
                 "import_module" if node.level == 0 and node.module == "importlib"
                 and alias.name == "import_module" else "other")

  def visit_Name(self, node: ast.Name) -> None:
    if isinstance(node.ctx, (ast.Store, ast.Del)):
      self._bind(node.id, "other")

  def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
    self._bind(node.name, "other")
    body = set(node.body)
    for child in ast.iter_child_nodes(node):
      if child not in body:
        self.visit(child)

  visit_AsyncFunctionDef = visit_FunctionDef

  def visit_ClassDef(self, node: ast.ClassDef) -> None:
    self._bind(node.name, "other")
    body = set(node.body)
    for child in ast.iter_child_nodes(node):
      if child not in body:
        self.visit(child)

  def visit_Lambda(self, node: ast.Lambda) -> None:
    self.visit(node.args)

  def visit_ListComp(self, node: ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp) -> None:
    # Comprehension loop variables have their own scope. Assignment
    # expressions, on the other hand, may bind in the containing scope.
    for item in ast.walk(node):
      if isinstance(item, ast.NamedExpr):
        self.visit(item.target)

  visit_SetComp = visit_ListComp
  visit_DictComp = visit_ListComp
  visit_GeneratorExp = visit_ListComp

  def visit_Global(self, node: ast.Global | ast.Nonlocal) -> None:
    for name in node.names:
      self._bind(name, "other")

  visit_Nonlocal = visit_Global

  def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
    if node.name:
      self._bind(node.name, "other")
    self.generic_visit(node)

  def visit_MatchAs(self, node: ast.MatchAs | ast.MatchStar) -> None:
    if node.name:
      self._bind(node.name, "other")
    self.generic_visit(node)

  visit_MatchStar = visit_MatchAs

  def visit_MatchMapping(self, node: ast.MatchMapping) -> None:
    if node.rest:
      self._bind(node.rest, "other")
    self.generic_visit(node)


def _scope_bindings(
  body: list[ast.stmt], parameters: ast.arguments | None = None,
) -> dict[str, set[str]]:
  collector = _ImportBindings(parameters)
  for statement in body:
    collector.visit(statement)
  return collector.names


def _call_argument(node: ast.Call, index: int, keyword: str) -> ast.AST | None:
  if index < len(node.args):
    return node.args[index]
  return next((item.value for item in node.keywords if item.arg == keyword), None)


class _ImportVisitor(ast.NodeVisitor):
  def __init__(self, source: str, path: str, is_package: bool, modules: dict[str, str]):
    self.source = source
    self.path = path
    self.is_package = is_package
    self.modules = modules
    self.scope = "module"
    self.edges: list[DependencyEdge] = []
    self.unresolved: list[dict[str, object]] = []
    self.unresolved_dynamic: list[dict[str, object]] = []
    self.bindings: list[tuple[str, dict[str, set[str]]]] = []

  def _binding(self, name: str) -> str | None:
    for index in range(len(self.bindings) - 1, -1, -1):
      kind, bindings = self.bindings[index]
      # Methods and nested classes do not close over enclosing class locals.
      if kind == "class" and index != len(self.bindings) - 1:
        continue
      if name in bindings:
        kinds = bindings[name]
        return next(iter(kinds)) if len(kinds) == 1 else "other"
    return None

  def visit_Module(self, node: ast.Module) -> None:
    self.bindings.append(("module", _scope_bindings(node.body)))
    for statement in node.body:
      self.visit(statement)
    self.bindings.pop()

  def _record(self, spelling: str, line: int, *, dynamic: bool = False, strict: bool = True) -> None:
    target = spelling if spelling in self.modules else None
    if target is None:
      if dynamic:
        # Namespace packages can be importable without an __init__.py.
        # Do not mistake a missing module file for a missing namespace.
        if (
          spelling.split(".")[0] in PYTHON_ROOTS
          and not any(module.startswith(spelling + ".") for module in self.modules)
        ):
          self.unresolved_dynamic.append({
            "path": self.path, "line": line, "import": spelling, "scope": self.scope,
          })
        return
      if strict and _strict_import_root(spelling):
        self.unresolved.append({"path": self.path, "line": line, "import": spelling})
      return
    self.edges.append(DependencyEdge("python_dynamic" if dynamic else "python_import", self.source, target, self.path, line, self.scope))

  def visit_Import(self, node: ast.Import) -> None:
    for alias in node.names:
      self._record(alias.name, node.lineno, strict=_strict_import_root(alias.name))

  def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
    base = _absolute_from_base(self.source, self.is_package, node.level, node.module)
    if not base:
      self.unresolved.append({"path": self.path, "line": node.lineno, "import": "." * node.level + (node.module or "")})
      return
    # A package may export attributes as well as child modules. Prefer the
    # child only when it exists; otherwise the package/module owns the import.
    for alias in node.names:
      child = f"{base}.{alias.name}"
      self._record(child if child in self.modules else base, node.lineno, strict=_strict_import_root(base))

  def _package_argument(self, node: ast.Call) -> str | None:
    package = _call_argument(node, 1, "package")
    if isinstance(package, ast.Constant) and isinstance(package.value, str):
      return package.value
    if isinstance(package, ast.Name) and self._binding(package.id) is None:
      if package.id == "__package__":
        return self.source if self.is_package else self.source.rpartition(".")[0]
      if package.id == "__name__" and self.is_package:
        return self.source
    return None

  def visit_Call(self, node: ast.Call) -> None:
    func = node.func
    builtin_import = (
      isinstance(func, ast.Name) and func.id == "__import__"
      and self._binding(func.id) is None
    )
    import_module = (
      isinstance(func, ast.Name) and self._binding(func.id) == "import_module"
    ) or (
      isinstance(func, ast.Attribute)
      and isinstance(func.value, ast.Name)
      and func.attr == "import_module"
      and (
        self._binding(func.value.id) == "importlib"
        or (func.value.id == "importlib" and self._binding(func.value.id) is None)
      )
    )
    first = _call_argument(node, 0, "name")
    if (builtin_import or import_module) and isinstance(first, ast.Constant) and isinstance(first.value, str):
      spelling = first.value
      if builtin_import:
        level = _call_argument(node, 4, "level")
        if not spelling.startswith(".") and (
          level is None or isinstance(level, ast.Constant) and level.value == 0
        ):
          self._record(spelling, node.lineno, dynamic=True, strict=False)
      elif spelling.startswith("."):
        package = self._package_argument(node)
        if package:
          level = len(spelling) - len(spelling.lstrip("."))
          resolved = _absolute_from_base(package, True, level, spelling[level:])
          if resolved:
            self._record(resolved, node.lineno, dynamic=True, strict=False)
          elif package.split(".")[0] in PYTHON_ROOTS:
            self.unresolved_dynamic.append({
              "path": self.path, "line": node.lineno,
              "import": f"{package}:{spelling}", "scope": self.scope,
            })
      else:
        self._record(spelling, node.lineno, dynamic=True, strict=False)
    self.generic_visit(node)

  def _visit_deferred(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
    previous = self.scope
    self.scope = "deferred" if previous == "module" else previous
    # Defaults, annotations and decorators use enclosing bindings.
    body = set(node.body)
    for child in ast.iter_child_nodes(node):
      if child not in body:
        self.visit(child)
    self.bindings.append(("function", _scope_bindings(node.body, node.args)))
    for statement in node.body:
      self.visit(statement)
    self.bindings.pop()
    self.scope = previous

  visit_FunctionDef = _visit_deferred
  visit_AsyncFunctionDef = _visit_deferred

  def visit_ClassDef(self, node: ast.ClassDef) -> None:
    body = set(node.body)
    for child in ast.iter_child_nodes(node):
      if child not in body:
        self.visit(child)
    self.bindings.append(("class", _scope_bindings(node.body)))
    for statement in node.body:
      self.visit(statement)
    self.bindings.pop()

  def visit_Lambda(self, node: ast.Lambda) -> None:
    self.visit(node.args)
    self.bindings.append(("function", _scope_bindings([], node.args)))
    self.visit(node.body)
    self.bindings.pop()

  def visit_ListComp(self, node: ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp) -> None:
    collector = _ImportBindings()
    for generator in node.generators:
      collector.visit(generator.target)
    # Only the outermost iterable is evaluated in the enclosing scope.
    self.visit(node.generators[0].iter)
    self.bindings.append(("function", collector.names))
    for index, generator in enumerate(node.generators):
      if index:
        self.visit(generator.iter)
      for condition in generator.ifs:
        self.visit(condition)
    if isinstance(node, ast.DictComp):
      self.visit(node.key)
      self.visit(node.value)
    else:
      self.visit(node.elt)
    self.bindings.pop()

  visit_SetComp = visit_ListComp
  visit_DictComp = visit_ListComp
  visit_GeneratorExp = visit_ListComp

  def visit_If(self, node: ast.If) -> None:
    is_type_checking = (
      isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING"
    ) or (
      isinstance(node.test, ast.Attribute) and node.test.attr == "TYPE_CHECKING"
    )
    self.visit(node.test)
    previous = self.scope
    if is_type_checking:
      self.scope = "type_checking"
    for item in node.body:
      self.visit(item)
    self.scope = previous
    for item in node.orelse:
      self.visit(item)


def python_inventory(
  root: Path,
) -> tuple[
  dict[str, str], tuple[DependencyEdge, ...],
  tuple[dict[str, object], ...], tuple[dict[str, object], ...],
]:
  files = _python_files(root)
  modules = {_module_name(path, root): path.relative_to(root).as_posix() for path in files}
  edges: list[DependencyEdge] = []
  unresolved: list[dict[str, object]] = []
  unresolved_dynamic: list[dict[str, object]] = []
  for path in files:
    source = _module_name(path, root)
    visitor = _ImportVisitor(source, modules[source], path.name == "__init__.py", modules)
    visitor.visit(ast.parse(path.read_text(encoding="utf-8"), filename=str(path)))
    edges.extend(visitor.edges)
    unresolved.extend(visitor.unresolved)
    unresolved_dynamic.extend(visitor.unresolved_dynamic)
  def location(row: dict[str, object]) -> tuple[str, int, str]:
    return str(row["path"]), int(row["line"]), str(row["import"])
  return (
    modules, tuple(sorted(set(edges))),
    tuple(sorted(unresolved, key=location)),
    tuple(sorted(unresolved_dynamic, key=location)),
  )


def build_inventory(root: Path = REPO_ROOT) -> Inventory:
  modules, python_edges, unresolved, unresolved_dynamic = python_inventory(root)
  cpp_root = root / "src"
  files = cpp_include_graph.iter_project_files(cpp_root, root)
  includes = cpp_include_graph.build_edges(files, src_root=cpp_root, repo_root=root)
  cpp_edges = tuple(sorted(
    DependencyEdge("cpp_include", edge.from_path, edge.to_path, edge.from_path, edge.line)
    for edge in includes
  ))
  cmake_edges = cmake_target_graph.build_edges(root / "CMakeLists.txt")
  return Inventory(
    python_modules=modules,
    python_edges=python_edges,
    cpp_files=tuple(path.relative_to(root).as_posix() for path in files),
    cpp_edges=cpp_edges,
    cmake_edges=cmake_edges,
    unresolved_python_imports=unresolved,
    unresolved_dynamic_python_imports=unresolved_dynamic,
  )


def summary(inventory: Inventory) -> dict[str, object]:
  python_pairs = {edge.identity() for edge in inventory.python_edges}
  cpp_pairs = {edge.identity() for edge in inventory.cpp_edges}
  package_edges = Counter((edge.source.split(".")[0], edge.target.split(".")[0]) for edge in inventory.python_edges)
  return {
    "scope": {
      "python_roots": list(PYTHON_ROOTS),
      "python_entrypoints": list(PYTHON_ENTRYPOINTS),
      "cpp_roots": ["src", "include", "native/kernel"],
      "python_edges": "statically resolved AST imports plus direct and unambiguous aliased literal dynamic calls with known package context",
      "cpp_edges": "includes resolved relative to the source file, src, include or kernel public include root",
      "cmake_edges": "project target_link_libraries calls; syntactic union of conditional branches",
      "excluded": "computed names/packages, ambiguous aliases, reflective calls, relative __import__ globals, preprocessor expansion, third-party imports/includes, CMake generator expression evaluation",
    },
    "python_modules": len(inventory.python_modules),
    "python_import_sites": len(inventory.python_edges),
    "python_module_edges": len(python_pairs),
    "python_multi_module_scc": _strongly_connected_components(inventory.python_edges),
    "python_package_edges": {f"{a} -> {b}": count for (a, b), count in sorted(package_edges.items())},
    "cpp_files": len(inventory.cpp_files),
    "cpp_include_sites": len(inventory.cpp_edges),
    "cpp_file_edges": len(cpp_pairs),
    "cpp_multi_file_scc": _strongly_connected_components(inventory.cpp_edges),
    "cmake_target_link_sites": len(inventory.cmake_edges),
    "cmake_target_edges": len({(edge.source, edge.target) for edge in inventory.cmake_edges}),
    "cmake_target_multi_target_scc": _strongly_connected_components(inventory.cmake_edges),
    "unresolved_internal_python_imports": list(inventory.unresolved_python_imports),
    "unresolved_dynamic_internal_python_imports": list(inventory.unresolved_dynamic_python_imports),
  }


def main() -> int:
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("--format", choices=("summary", "json"), default="summary")
  args = parser.parse_args()
  inventory = build_inventory()
  report = summary(inventory)
  if args.format == "json":
    report["python_edges"] = [asdict(edge) for edge in inventory.python_edges]
    report["cpp_edges"] = [asdict(edge) for edge in inventory.cpp_edges]
    report["cmake_edges"] = [asdict(edge) for edge in inventory.cmake_edges]
  print(json.dumps(report, indent=2, ensure_ascii=True, sort_keys=True))
  return 0


if __name__ == "__main__":
  raise SystemExit(main())
