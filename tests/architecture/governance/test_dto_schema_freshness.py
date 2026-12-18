from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest


REPO_ROOT = Path(__file__).resolve().parents[3]
GENERATOR = REPO_ROOT / "tools" / "maintenance" / "dto_schema" / "generate.py"
SCHEMAS_DIR = GENERATOR.parent / "schemas"

_BUILDER_DIR = "gym_envs/scenario_loader/_generated"

_SAFETY_SCHEMA = (
  "tools/maintenance/dto_schema/schemas/learning/safety_runtime_inputs_fields.py"
)

EXPECTED_PYTHON_BUILDERS = {
  _SAFETY_SCHEMA: f"{_BUILDER_DIR}/safety_runtime_inputs_builder.py",
}

EXPECTED_PACKAGE_INIT = f"{_BUILDER_DIR}/__init__.py"
EXPECTED_CONTENT_MIRROR = "python/content/capability_bundles/registry.py"


def _run_generator(*args: str) -> subprocess.CompletedProcess[str]:
  return subprocess.run(
    [sys.executable, str(GENERATOR), *args],
    cwd=REPO_ROOT,
    check=False,
    capture_output=True,
    text=True,
  )


@pytest.mark.static_check
def test_dto_schema_generated_outputs_are_fresh_and_registered() -> None:
  check_result = _run_generator("--check")
  assert check_result.returncode == 0, (
    "DTO schema outputs are stale or the generator failed:\n"
    f"{check_result.stdout}{check_result.stderr}"
  )

  manifest_result = _run_generator("--manifest")
  assert manifest_result.returncode == 0, (
    "DTO schema manifest generation failed:\n"
    f"{manifest_result.stdout}{manifest_result.stderr}"
  )
  manifest = json.loads(manifest_result.stdout)
  entries = manifest["schemas"]

  outputs_by_schema = {entry["schema"]: entry["output"] for entry in entries}
  assert manifest["python_builder_package_init"] == EXPECTED_PACKAGE_INIT

  # The builder half is a whitelist, not a projection of the registry: a
  # schema outside it renders an .inc and reports a null builder. Asserting
  # the null set explicitly means a builder silently regrowing for an
  # unlisted schema fails here rather than only in the orphan scan.
  builders = {
    entry["schema"]: entry["python_builder"]
    for entry in entries
    if entry["python_builder"] is not None
  }
  assert builders == EXPECTED_PYTHON_BUILDERS
  assert manifest["python_builder_schemas"] == ["safety_runtime_inputs"]
  assert manifest["content_plain_dto_mirror"] == {
    "output": EXPECTED_CONTENT_MIRROR,
    "schemas": [
      "typed_platform_spawn_request", "platform_capability", "capability_bundle", "resolved_platform_spawn_plan",
    ],
    "classes": [
      "SpawnPlacement", "ExpandedCapability", "ExpandedCapabilityBundle",
      "ExpandedResolvedSpawnPlan", "ExpandedTypedPlatformRequest",
    ],
  }

  all_artifacts = (
    [entry["output"] for entry in entries]
    + list(EXPECTED_PYTHON_BUILDERS.values())
    + [EXPECTED_PACKAGE_INIT, EXPECTED_CONTENT_MIRROR]
  )
  assert len(set(all_artifacts)) == len(all_artifacts)

  schema_modules = {
    path.relative_to(REPO_ROOT).as_posix()
    for path in SCHEMAS_DIR.rglob("*.py")
    if path.name != "__init__.py"
  }
  assert schema_modules == set(outputs_by_schema)
  assert all(REPO_ROOT.joinpath(path).is_file() for path in all_artifacts)


def test_dto_generator_rejects_stale_and_orphaned_artifacts(tmp_path: Path) -> None:
  manifest = json.loads(_run_generator("--manifest").stdout)
  entries = manifest["schemas"]
  outputs_by_schema = {entry["schema"]: entry["output"] for entry in entries}
  all_artifacts = [entry["output"] for entry in entries] + list(EXPECTED_PYTHON_BUILDERS.values()) + [EXPECTED_PACKAGE_INIT, EXPECTED_CONTENT_MIRROR]
  isolated_root = tmp_path / "checkout"
  for path in all_artifacts:
    source = REPO_ROOT / path
    target = isolated_root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(source.read_bytes())

  clean_result = _run_generator("--check", "--repo-root", str(isolated_root))
  assert clean_result.returncode == 0, (
    "isolated artifact copy should be fresh; a stale entry here means the "
    "manifest does not register every generated artifact:\n"
    f"{clean_result.stdout}{clean_result.stderr}"
  )

  stale_inc_path = isolated_root / outputs_by_schema[
    "tools/maintenance/dto_schema/schemas/learning/flight_shaping_shared_fields.py"
  ]
  original_inc = stale_inc_path.read_bytes()
  modified_inc = original_inc.replace(
    b"EF_FLIGHT_SHAPING_FIELD(double, altitude_progress_weight, 0.0)",
    b"EF_FLIGHT_SHAPING_FIELD(double, altitude_progress_weight, 1.0)",
    1,
  )
  assert modified_inc != original_inc
  stale_inc_path.write_bytes(modified_inc)

  stale_result = _run_generator("--check", "--repo-root", str(isolated_root))
  assert stale_result.returncode == 1
  assert (
    "stale: src/core/mission/runtime/detail/flight_shaping_shared_fields.inc"
    in stale_result.stdout
  )
  assert "-EF_FLIGHT_SHAPING_FIELD(double, altitude_progress_weight, 1.0)" in (
    stale_result.stdout
  )
  stale_inc_path.write_bytes(original_inc)

  stale_builder_rel = EXPECTED_PYTHON_BUILDERS[_SAFETY_SCHEMA]
  stale_builder_path = isolated_root / stale_builder_rel
  original_builder = stale_builder_path.read_bytes()
  stale_builder_path.write_bytes(original_builder + b"# drift\n")

  stale_builder_result = _run_generator(
    "--check", "--repo-root", str(isolated_root)
  )
  assert stale_builder_result.returncode == 1
  assert f"stale: {stale_builder_rel}" in stale_builder_result.stdout
  assert "-# drift" in stale_builder_result.stdout
  stale_builder_path.write_bytes(original_builder)

  # The plain mirror lives within its existing handwritten owner. Rewriting a
  # stale generated field must leave the owner implementation byte-identical.
  mirror_path = isolated_root / EXPECTED_CONTENT_MIRROR
  original_mirror = mirror_path.read_bytes()
  newline = b"\r\n" if b"\r\n" in original_mirror else b"\n"
  owner_note = b"# independent owner change" + newline
  drifted_mirror = original_mirror.replace(b"world_index: int = 0", b"world_index: int = 1", 1) + owner_note
  assert drifted_mirror != original_mirror + owner_note
  mirror_path.write_bytes(drifted_mirror)
  stale_mirror_result = _run_generator("--check", "--repo-root", str(isolated_root))
  assert stale_mirror_result.returncode == 1
  assert f"stale: {EXPECTED_CONTENT_MIRROR}" in stale_mirror_result.stdout
  write_mirror_result = _run_generator("--write", "--repo-root", str(isolated_root))
  assert write_mirror_result.returncode == 0
  assert mirror_path.read_bytes() == original_mirror + owner_note

  missing_marker = original_mirror.replace(b"# END GENERATED CONTENT DTO MIRRORS" + newline, b"", 1)
  assert missing_marker != original_mirror
  mirror_path.write_bytes(missing_marker)
  invalid_mirror_result = _run_generator("--write", "--repo-root", str(isolated_root))
  assert invalid_mirror_result.returncode == 1
  assert f"invalid: {EXPECTED_CONTENT_MIRROR}" in invalid_mirror_result.stdout
  assert mirror_path.read_bytes() == missing_marker
  mirror_path.write_bytes(original_mirror)

  restored_result = _run_generator("--check", "--repo-root", str(isolated_root))
  assert restored_result.returncode == 0

  # The generated package directory is fully generator-owned: a *.py file no
  # registered schema owns fails --check and is removed by --write.
  rogue_rel = f"{_BUILDER_DIR}/rogue_orphan_builder.py"
  rogue_path = isolated_root / rogue_rel
  rogue_path.write_bytes(b"# rogue\n")

  unexpected_result = _run_generator(
    "--check", "--repo-root", str(isolated_root)
  )
  assert unexpected_result.returncode == 1
  assert f"unexpected: {rogue_rel}" in unexpected_result.stdout

  write_result = _run_generator("--write", "--repo-root", str(isolated_root))
  assert write_result.returncode == 0
  assert f"removed: {rogue_rel}" in write_result.stdout
  assert not rogue_path.exists()

  final_result = _run_generator("--check", "--repo-root", str(isolated_root))
  assert final_result.returncode == 0


def test_content_mirror_requires_explicit_disposition_for_new_runtime_fields() -> None:
  from dataclasses import replace

  from tools.maintenance.dto_schema import content_mirrors, generate

  schemas = tuple(schema for _, schema in generate.load_schemas())
  owner_bytes = (REPO_ROOT / EXPECTED_CONTENT_MIRROR).read_bytes()
  crlf_owner = owner_bytes.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
  assert content_mirrors.render_owner_bytes(schemas, crlf_owner) == crlf_owner

  changed = tuple(
    replace(schema, fields=(*schema.fields, replace(schema.fields[0], name="new_runtime_field")))
    if schema.name == "platform_capability" else schema
    for schema in schemas
  )
  with pytest.raises(ValueError, match="review the plain Content field projection"):
    content_mirrors.render_owner_bytes(changed, owner_bytes)


@pytest.mark.parametrize("case,count", [("missing", 0), ("duplicate", 2)])
def test_content_mirror_requires_exactly_one_registration_per_selected_schema(case: str, count: int) -> None:
  from dataclasses import replace

  from tools.maintenance.dto_schema import content_mirrors, generate

  schemas = tuple(schema for _, schema in generate.load_schemas())
  selected = next(schema for schema in schemas if schema.name == "platform_capability")
  if case == "missing":
    changed = tuple(schema for schema in schemas if schema is not selected)
  else:
    # A different output path passes the global output-path check. The plain
    # mirror must still refuse two candidate schemas for the same name, not
    # silently render a different default from whichever one came last.
    duplicate = replace(
      selected, output_path="src/runtime/contracts/detail/platform/duplicate_capability.inc",
      fields=tuple(replace(field, default="false") if field.name == "required" else field for field in selected.fields),
    )
    changed = (*schemas, duplicate)

  owner_bytes = (REPO_ROOT / EXPECTED_CONTENT_MIRROR).read_bytes()
  with pytest.raises(ValueError, match=rf"exactly one schema registration for 'platform_capability'; found {count}"):
    content_mirrors.render_owner_bytes(changed, owner_bytes)


def test_classify_generated_files_case_handling() -> None:
  """Case-variant spellings of managed artifacts are never deletable orphans.

  The default classification folds case unconditionally (str.casefold):
  Python cannot tell from a path string whether the underlying filesystem
  folds case (os.path.normcase stays the identity on a POSIX Python even
  over case-insensitive APFS), so a case variant of a managed artifact must
  never reach the --write deletion loop on any platform. The strict
  identity regime remains available to callers that inject it explicitly.
  """
  from tools.maintenance.dto_schema import generate

  owned = {
    f"{_BUILDER_DIR}/alpha_builder.py",
    f"{_BUILDER_DIR}/__init__.py",
  }
  exact = f"{_BUILDER_DIR}/alpha_builder.py"
  variant = f"{_BUILDER_DIR}/Alpha_Builder.py"
  rogue = f"{_BUILDER_DIR}/rogue_builder.py"

  # Exact spellings are owned regardless of normalizer.
  for normalize in (str.lower, str):
    unexpected, mismatched = generate.classify_generated_files(
      owned, [exact, f"{_BUILDER_DIR}/__init__.py"], normalize=normalize
    )
    assert unexpected == ()
    assert mismatched == ()

  # Default regime (str.casefold on every platform): the variant folds onto
  # the managed artifact, so it is a protected case mismatch and never a
  # deletable orphan -- on a case-insensitive filesystem unlinking it would
  # destroy the managed file itself.
  unexpected, mismatched = generate.classify_generated_files(
    owned, [variant, rogue]
  )
  assert unexpected == (rogue,)
  assert mismatched == ((variant, exact),)

  # An injected case-insensitive normalizer classifies the same way.
  unexpected, mismatched = generate.classify_generated_files(
    owned, [variant, rogue], normalize=str.lower
  )
  assert unexpected == (rogue,)
  assert mismatched == ((variant, exact),)

  # Strict regime only by explicit injection (identity normalizer): the
  # variant is then treated as a genuinely distinct file, hence an orphan.
  unexpected, mismatched = generate.classify_generated_files(
    owned, [variant, rogue], normalize=str
  )
  assert unexpected == tuple(sorted([variant, rogue]))
  assert mismatched == ()


def test_scan_generated_package_matches_py_suffix_case_insensitively(
  tmp_path: Path,
) -> None:
  """A stale builder cannot dodge the scan through an upper-case extension."""
  from tools.maintenance.dto_schema import generate

  package_dir = tmp_path / _BUILDER_DIR
  package_dir.mkdir(parents=True)
  (package_dir / "ROGUE.PY").write_bytes(b"# rogue\n")

  unexpected, mismatched = generate.scan_generated_package((), tmp_path)
  assert unexpected == (f"{_BUILDER_DIR}/ROGUE.PY",)
  assert mismatched == ()


def test_check_and_write_fail_closed_on_case_mismatch(
  tmp_path: Path,
  monkeypatch: pytest.MonkeyPatch,
  capsys: pytest.CaptureFixture[str],
) -> None:
  """An injected case mismatch makes --check fail and --write refuse deletion."""
  from tools.maintenance.dto_schema import generate

  actual = f"{_BUILDER_DIR}/Alpha_Builder.py"
  registered = f"{_BUILDER_DIR}/alpha_builder.py"
  monkeypatch.setattr(
    generate,
    "scan_generated_package",
    lambda registrations, output_root: ((), ((actual, registered),)),
  )
  monkeypatch.setattr(generate, "_content_owner_output", lambda registrations, output_root: (b"", b""))

  # Lay out the only registration-independent artifact so the mismatch is
  # the sole failure source for --check.
  init_path = tmp_path / EXPECTED_PACKAGE_INIT
  init_path.parent.mkdir(parents=True, exist_ok=True)
  init_path.write_bytes(generate.python_builder.render_package_init_bytes())

  assert generate.check_outputs((), tmp_path) == 1
  check_out = capsys.readouterr().out
  assert f"case-mismatch: {actual}" in check_out
  assert registered in check_out

  # write_outputs must refuse deletion (nothing to unlink here: attempting
  # one would raise FileNotFoundError) and exit nonzero.
  assert generate.write_outputs((), tmp_path) == 1
  write_out = capsys.readouterr().out
  assert f"case mismatch (not removed): {actual}" in write_out
  assert "refusing to delete" in write_out


def test_registry_and_schema_directory_must_agree(
  monkeypatch: pytest.MonkeyPatch,
) -> None:
  """Every command refuses to run when schemas/ and SCHEMA_MODULES diverge."""
  from tools.maintenance.dto_schema import generate

  unregistered, missing = generate.registry_inconsistencies(
    generate.SCHEMA_MODULES, generate.SCHEMAS_DIR
  )
  assert unregistered == ()
  assert missing == ()

  original = generate.SCHEMA_MODULES

  monkeypatch.setattr(generate, "SCHEMA_MODULES", original[:-1])
  with pytest.raises(ValueError, match="not in SCHEMA_MODULES"):
    generate.load_schemas()

  phantom = f"{generate.SCHEMAS_PACKAGE}.phantom_missing_fields"
  monkeypatch.setattr(generate, "SCHEMA_MODULES", original + (phantom,))
  with pytest.raises(ValueError, match="missing on disk"):
    generate.load_schemas()


@pytest.mark.parametrize(
  ("content", "expected"),
  [(b"a\nb\n", "\n"), (b"a\r\nb\r\n", "\r\n"),
   (b"a\r\nb\n", None), (b"a\rb", None), (b"", "\n")],
)
def test_generated_line_ending_detection(content: bytes, expected: str | None) -> None:
  from tools.maintenance.generated_file_checks import uniform_line_ending

  assert uniform_line_ending(content) == expected
