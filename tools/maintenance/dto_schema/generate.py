#!/usr/bin/env python3
"""Generate or verify all checked-in DTO artifacts from declarative schemas.

One command covers every generated product: the C++ X-macro .inc fragments,
the Python builder modules under gym_envs/scenario_loader/_generated/, and
that package's __init__.py, plus the bounded plain Content DTO declaration
block in its handwritten owner registry.

The two halves have different coverage: every registered schema renders an
.inc fragment, while a Python builder is rendered only for the schemas in
python_builder.BUILDER_SCHEMA_NAMES. A builder for an unlisted schema is
therefore an orphan by construction and is removed by --write.

Beyond per-file byte comparison, the CLI is self-contained on two integrity
properties so no separate test is needed to trust a green --check:

- the schemas/ directory and the SCHEMA_MODULES registry must agree (a
  schema module that exists on disk but is unregistered, or registered but
  missing, aborts every command);
- gym_envs/scenario_loader/_generated/ is a fully generated directory, so
  *.py files there that no whitelisted schema owns fail --check and are
  removed by --write. Ownership is compared case-insensitively on every
  platform (str.casefold): a directory entry that matches a registered
  artifact except for spelling case is reported as a case mismatch and is
  never deleted, because the generator cannot tell from a path string
  whether the underlying filesystem folds case (e.g. APFS under a POSIX
  Python), and deleting the wrong directory entry would destroy the very
  file the write loop manages.
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Callable, Collection, Iterable
import functools
import importlib
import json
from pathlib import Path
import sys
from types import ModuleType


REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
  sys.path.insert(0, str(REPO_ROOT))

from tools.maintenance.dto_schema import content_mirrors, python_builder  # noqa: E402
from tools.maintenance.generated_file_checks import diff_summary, encode_generated_text, uniform_line_ending  # noqa: E402
from tools.maintenance.dto_schema.model import DtoSchema  # noqa: E402
from tools.maintenance.dto_schema.schemas import SCHEMA_MODULES  # noqa: E402


SCHEMAS_PACKAGE = "tools.maintenance.dto_schema.schemas"
SCHEMAS_DIR = Path(__file__).resolve().parent / "schemas"


def _load_schema(module_name: str) -> DtoSchema:
  module: ModuleType = importlib.import_module(module_name)
  schema = getattr(module, "SCHEMA", None)
  if not isinstance(schema, DtoSchema):
    raise TypeError(f"{module_name} must export SCHEMA: DtoSchema")
  return schema


def registry_inconsistencies(
  registered_modules: tuple[str, ...],
  schemas_dir: Path,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
  """Compare the SCHEMA_MODULES registry against the schemas/ directory.

  Returns (unregistered, missing): schema modules present on disk but absent
  from the registry, and registered module names without a backing file.
  Schema modules live in grouped subpackages, so the scan is recursive and
  module names are derived from the path relative to schemas/.
  """
  on_disk = {
    ".".join(
      (SCHEMAS_PACKAGE, *path.relative_to(schemas_dir).with_suffix("").parts)
    )
    for path in schemas_dir.rglob("*.py")
    if path.name != "__init__.py"
  }
  registered = set(registered_modules)
  return (
    tuple(sorted(on_disk - registered)),
    tuple(sorted(registered - on_disk)),
  )


def load_schemas() -> tuple[tuple[str, DtoSchema], ...]:
  unregistered, missing = registry_inconsistencies(SCHEMA_MODULES, SCHEMAS_DIR)
  if unregistered or missing:
    problems = []
    if unregistered:
      problems.append(
        "schema modules on disk but not in SCHEMA_MODULES: "
        f"{list(unregistered)}"
      )
    if missing:
      problems.append(
        f"registered schema modules missing on disk: {list(missing)}"
      )
    raise ValueError("; ".join(problems))
  registrations = tuple(
    (module_name, _load_schema(module_name)) for module_name in SCHEMA_MODULES
  )
  output_paths = [schema.output_path for _, schema in registrations]
  duplicates = sorted(
    path for path, count in Counter(output_paths).items() if count > 1
  )
  if duplicates:
    raise ValueError(f"duplicate generated output registrations: {duplicates}")
  return registrations


def render_schema(schema: DtoSchema, line_ending: str = "\n") -> bytes:
  parts = [schema.file_header]
  for field in schema.fields:
    if field.comment:
      parts.append(f"// {field.comment}\n")
    parts.append(
      f"{field.group}({field.cpp_type}, {field.name}, {field.default})\n"
    )
  parts.append(schema.file_footer)
  return encode_generated_text("".join(parts), line_ending)


def artifact_renderers(
  registrations: tuple[tuple[str, DtoSchema], ...],
) -> tuple[tuple[str, Callable[[str], bytes]], ...]:
  """All generated artifacts as (repo-relative path, render(line_ending)) pairs."""
  artifacts: list[tuple[str, Callable[[str], bytes]]] = []
  for _, schema in registrations:
    artifacts.append((schema.output_path, functools.partial(render_schema, schema)))
  for _, schema in registrations:
    if not python_builder.has_python_builder(schema):
      continue
    artifacts.append(
      (
        python_builder.builder_output_path(schema),
        functools.partial(python_builder.render_builder_bytes, schema),
      )
    )
  artifacts.append(
    (python_builder.PACKAGE_INIT_PATH, python_builder.render_package_init_bytes)
  )
  paths = [path for path, _ in artifacts]
  duplicates = sorted(path for path, count in Counter(paths).items() if count > 1)
  if duplicates:
    raise ValueError(f"duplicate generated artifact paths: {duplicates}")
  return tuple(artifacts)


def manifest_payload(
  registrations: tuple[tuple[str, DtoSchema], ...],
) -> dict[str, object]:
  schemas: list[dict[str, object]] = []
  for module_name, schema in registrations:
    group_counts = Counter(field.group for field in schema.fields)
    schemas.append(
      {
        "name": schema.name,
        "schema": module_name.replace(".", "/") + ".py",
        "output": schema.output_path,
        # null for a schema outside python_builder.BUILDER_SCHEMA_NAMES: it
        # renders an .inc fragment but no Python builder.
        "python_builder": (
          python_builder.builder_output_path(schema)
          if python_builder.has_python_builder(schema)
          else None
        ),
        "field_count": len(schema.fields),
        "groups": dict(sorted(group_counts.items())),
      }
    )
  return {
    "version": 3,
    "generator": "tools/maintenance/dto_schema/generate.py",
    "canonical_line_ending": "LF",
    "schemas": schemas,
    "python_builder_schemas": sorted(python_builder.BUILDER_SCHEMA_NAMES),
    "python_builder_package_init": python_builder.PACKAGE_INIT_PATH,
    "content_plain_dto_mirror": {
      "output": content_mirrors.OUTPUT_PATH,
      "schemas": list(content_mirrors.SCHEMA_NAMES),
      "classes": list(content_mirrors.CLASS_NAMES),
    },
  }


def classify_generated_files(
  owned: Collection[str],
  found: Iterable[str],
  normalize: Callable[[str], str] = str.casefold,
) -> tuple[tuple[str, ...], tuple[tuple[str, str], ...]]:
  """Split scanned generated-package paths into orphans and case mismatches.

  Ownership is decided on normalize-folded paths (str.casefold by default,
  so case is folded unconditionally on every platform). A found path that
  folds onto a registered artifact but differs in exact spelling is a
  (actual, registered) case mismatch: on a case-insensitive filesystem it
  is the very directory entry the write loop manages, so it must never be
  classified as a deletable orphan. Python cannot tell from a path string
  whether the filesystem folds case (os.path.normcase is the identity on a
  POSIX Python even over case-insensitive APFS), so the classification
  refuses to delete on every platform and defers case-variant cleanup to a
  human. Only paths that fold onto nothing registered are orphans.
  """
  owned_by_norm = {normalize(path): path for path in owned}
  unexpected: list[str] = []
  mismatched: list[tuple[str, str]] = []
  for path in found:
    canonical = owned_by_norm.get(normalize(path))
    if canonical is None:
      unexpected.append(path)
    elif canonical != path:
      mismatched.append((path, canonical))
  return tuple(sorted(unexpected)), tuple(sorted(mismatched))


def scan_generated_package(
  registrations: tuple[tuple[str, DtoSchema], ...],
  output_root: Path,
) -> tuple[tuple[str, ...], tuple[tuple[str, str], ...]]:
  """Classify the generated package's top-level *.py files.

  The generated package directory holds only generator output, so any other
  Python file there is a stale or hand-added artifact. Only regular files at
  the directory's top level are scanned; directories (even ones named like
  x.py), __pycache__, and non-.py entries are ignored. The .py suffix is
  matched case-insensitively so the scan behaves the same on case-folding
  and case-sensitive filesystems.
  """
  package_dir = output_root / python_builder.GENERATED_PACKAGE_DIR
  if not package_dir.is_dir():
    return ((), ())
  owned = {
    python_builder.builder_output_path(schema)
    for _, schema in registrations
    if python_builder.has_python_builder(schema)
  }
  owned.add(python_builder.PACKAGE_INIT_PATH)
  found = tuple(
    f"{python_builder.GENERATED_PACKAGE_DIR}/{path.name}"
    for path in package_dir.iterdir()
    if path.is_file() and path.suffix.casefold() == ".py"
  )
  return classify_generated_files(owned, found)


def _content_owner_output(
  registrations: tuple[tuple[str, DtoSchema], ...], output_root: Path,
) -> tuple[bytes, bytes]:
  actual = (output_root / content_mirrors.OUTPUT_PATH).read_bytes()
  expected = content_mirrors.render_owner_bytes(tuple(schema for _, schema in registrations), actual)
  return actual, expected


def check_outputs(
  registrations: tuple[tuple[str, DtoSchema], ...],
  output_root: Path,
) -> int:
  stale = False
  try:
    actual, expected = _content_owner_output(registrations, output_root)
  except (OSError, ValueError) as exc:
    print(f"invalid: {content_mirrors.OUTPUT_PATH}: {exc}")
    return 1
  if actual == expected:
    print(f"up-to-date: {content_mirrors.OUTPUT_PATH}")
  else:
    stale = True
    print(f"stale: {content_mirrors.OUTPUT_PATH}")
    print(diff_summary(content_mirrors.OUTPUT_PATH, actual, expected))
  for path, render in artifact_renderers(registrations):
    target = output_root / path
    actual = target.read_bytes() if target.is_file() else b""
    line_ending = uniform_line_ending(actual)
    expected = render(line_ending or "\n")
    if actual == expected:
      print(f"up-to-date: {path}")
      continue
    stale = True
    print(f"stale: {path}")
    print(diff_summary(path, actual, expected))
  unexpected, case_mismatched = scan_generated_package(
    registrations, output_root
  )
  for path in unexpected:
    stale = True
    print(f"unexpected: {path}")
    print(
      "  file is not owned by any registered schema; remove it or run "
      "generate.py --write"
    )
  for actual, registered in case_mismatched:
    stale = True
    print(f"case-mismatch: {actual}")
    print(
      f"  directory entry differs from registered artifact {registered} "
      "only by case; rename it by hand (generate.py never deletes it)"
    )
  return 1 if stale else 0


def write_outputs(
  registrations: tuple[tuple[str, DtoSchema], ...],
  output_root: Path,
) -> int:
  # Preflight this handwritten owner before changing any generated artifacts.
  # A missing or ambiguous block must never be recreated by overwriting code.
  try:
    actual, expected = _content_owner_output(registrations, output_root)
  except (OSError, ValueError) as exc:
    print(f"invalid: {content_mirrors.OUTPUT_PATH}: {exc}")
    return 1
  if actual == expected:
    print(f"unchanged: {content_mirrors.OUTPUT_PATH}")
  else:
    (output_root / content_mirrors.OUTPUT_PATH).write_bytes(expected)
    print(f"wrote: {content_mirrors.OUTPUT_PATH}")
  for path, render in artifact_renderers(registrations):
    target = output_root / path
    actual = target.read_bytes() if target.is_file() else b""
    line_ending = uniform_line_ending(actual)
    expected = render(line_ending or "\n")
    if target.is_file() and actual == expected:
      print(f"unchanged: {path}")
      continue
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(expected)
    print(f"wrote: {path}")
  unexpected, case_mismatched = scan_generated_package(
    registrations, output_root
  )
  for path in unexpected:
    (output_root / path).unlink()
    print(f"removed: {path}")
  for actual, registered in case_mismatched:
    print(f"case mismatch (not removed): {actual}")
    print(
      f"  directory entry differs from registered artifact {registered} "
      "only by case; refusing to delete, rename it by hand"
    )
  return 1 if case_mismatched else 0


def _build_parser() -> argparse.ArgumentParser:
  parser = argparse.ArgumentParser(
    description=(
      "Generate checked-in DTO artifacts: X-macro fragments, Python "
      "builders, the _generated package __init__, and plain Content mirrors."
    )
  )
  action = parser.add_mutually_exclusive_group(required=True)
  action.add_argument("--check", action="store_true", help="fail on stale outputs")
  action.add_argument("--write", action="store_true", help="write generated outputs")
  action.add_argument(
    "--manifest",
    action="store_true",
    help="print the registered schema/output manifest as JSON",
  )
  parser.add_argument(
    "--repo-root",
    type=Path,
    default=REPO_ROOT,
    help="override the output root (primarily for isolated checks)",
  )
  return parser


def main(argv: list[str] | None = None) -> int:
  args = _build_parser().parse_args(argv)
  registrations = load_schemas()
  if args.manifest:
    print(json.dumps(manifest_payload(registrations), indent=2, sort_keys=True))
    return 0
  if args.write:
    return write_outputs(registrations, args.repo_root)
  return check_outputs(registrations, args.repo_root)


if __name__ == "__main__":
  raise SystemExit(main())
