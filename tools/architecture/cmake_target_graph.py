"""Small, source-only CMake target link graph scanner.

This intentionally extracts only project target-to-target links from
``target_link_libraries``. It does not evaluate CMake conditions or claim that
link order, generator expressions, or imported third-party targets are fully
resolved.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, order=True)
class CMakeTargetEdge:
  source: str
  target: str
  path: str
  line: int


def _strip_comments(text: str) -> str:
  text = re.sub(
    r"#\[(=*)\[.*?\]\1\]",
    lambda match: "\n" * match.group().count("\n"),
    text,
    flags=re.DOTALL,
  )
  lines: list[str] = []
  for line in text.splitlines():
    quote = False
    escaped = False
    output: list[str] = []
    for char in line:
      if char == '"' and not escaped:
        quote = not quote
      if char == "#" and not quote:
        break
      output.append(char)
      escaped = char == "\\" and not escaped
      if char != "\\":
        escaped = False
    lines.append("".join(output))
  return "\n".join(lines)


def _commands(text: str, name: str) -> list[tuple[int, str]]:
  pattern = re.compile(rf"(?im)^\s*{re.escape(name)}\s*\(")
  results: list[tuple[int, str]] = []
  for match in pattern.finditer(text):
    depth = 1
    quote = False
    escaped = False
    index = match.end()
    start = index
    while index < len(text) and depth:
      char = text[index]
      if char == '"' and not escaped:
        quote = not quote
      elif not quote and char == "(":
        depth += 1
      elif not quote and char == ")":
        depth -= 1
      escaped = char == "\\" and not escaped
      if char != "\\":
        escaped = False
      index += 1
    if depth == 0:
      line = text.count("\n", 0, match.start()) + 1
      results.append((line, text[start : index - 1]))
  return results


def _tokens(body: str) -> list[str]:
  return re.findall(r'"([^"\\]*(?:\\.[^"\\]*)*)"|([^\s()]+)', body)


def _token_values(body: str) -> list[str]:
  return [quoted or bare for quoted, bare in _tokens(body)]


def build_edges(cmake_path: Path) -> tuple[CMakeTargetEdge, ...]:
  # Follow literal source subdirectories only. Dynamic/generated directory names
  # and conditions remain unevaluated; configured target manifests are separate.
  sources: dict[Path, str] = {}
  pending = [cmake_path]
  while pending:
    path = pending.pop()
    if path in sources:
      continue
    text = _strip_comments(path.read_text(encoding="utf-8"))
    sources[path] = text
    for _, body in _commands(text, "add_subdirectory"):
      tokens = _token_values(body)
      if not tokens or "$" in tokens[0]:
        continue
      directory = Path(tokens[0])
      if directory.is_absolute():
        continue
      child = (path.parent / directory / "CMakeLists.txt").resolve()
      if child.is_file():
        pending.append(child)

  target_names: set[str] = set()
  aliases: dict[str, str] = {}
  for text in sources.values():
    declarations = (
      _commands(text, "add_library")
      + _commands(text, "add_executable")
      + _commands(text, "nanobind_add_module")
    )
    for _, body in declarations:
      tokens = _token_values(body)
      if len(tokens) >= 3 and tokens[1].upper() == "ALIAS":
        aliases[tokens[0]] = tokens[2]
      elif tokens and tokens[0].startswith("ef_"):
        target_names.add(tokens[0])

  edges: set[CMakeTargetEdge] = set()
  scopes = {"PRIVATE", "PUBLIC", "INTERFACE"}
  for path, text in sources.items():
    for line, body in _commands(text, "target_link_libraries"):
      tokens = _token_values(body)
      if not tokens:
        continue
      source = tokens[0]
      if source not in target_names:
        continue
      for token in tokens[1:]:
        if token.upper() in scopes or token.startswith("${") or token.startswith("$<"):
          continue
        target = aliases.get(token, token)
        if target in target_names:
          edges.add(CMakeTargetEdge(source, target, path.as_posix(), line))
  return tuple(sorted(edges))
