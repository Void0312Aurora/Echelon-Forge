from __future__ import annotations

import hashlib
import json
import os
import platform
from pathlib import Path
import shutil
import sys
import unicodedata
import subprocess

from jsonschema import Draft202012Validator
import pytest

from python.simulation.composition import projection as request_contract
from python.simulation.composition import manifest as composition_contract
from python.simulation.composition.package_provenance import SOURCE_INVENTORY_PATHS


REPO_ROOT = Path(__file__).resolve().parents[3]
PACKAGE = REPO_ROOT / "python/simulation/composition"
FIXTURES = REPO_ROOT / "tests/architecture/composition/fixtures"
PACKAGE_DESCRIPTOR = PACKAGE / "packages/default-compatibility.package.json"
DEFAULT_OVERLAY = PACKAGE / "overlays/default-compatibility.default.v1.json"
PACKAGE_CONTRACTS = PACKAGE / "contracts"


def _native_conformance_binary() -> Path | None:
  configured = os.environ.get("CMO_BUILD_DIR")
  if configured:
    root = Path(configured)
    roots = (root if root.is_absolute() else REPO_ROOT / root,)
  else:
    roots = (
      REPO_ROOT / "build-runtime-composition",
      REPO_ROOT.parent.parent / "build-runtime-composition",
      REPO_ROOT / "build-workshop",
      REPO_ROOT.parent.parent / "build-workshop",
    )
  for root in roots:
    for configuration in ("", "Release", "Debug"):
      for suffix in ("", ".exe"):
        candidate = root / configuration / f"ef_runtime_composition_conformance_test{suffix}"
        if candidate.is_file():
          return candidate
  if configured:
    raise RuntimeError(
      "CMO_BUILD_DIR does not contain ef_runtime_composition_conformance_test: "
      f"{roots[0]}"
    )
  return None


@pytest.mark.parametrize("suffix", ("", ".exe"))
@pytest.mark.parametrize("configuration", ("", "Release", "Debug"))
@pytest.mark.parametrize("relative", (False, True))
def test_native_conformance_lookup_uses_the_explicit_build(
  tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
  suffix: str, configuration: str, relative: bool,
) -> None:
  monkeypatch.setitem(globals(), "REPO_ROOT", tmp_path)
  build = tmp_path / "private-build"
  binary = build / configuration / f"ef_runtime_composition_conformance_test{suffix}"
  binary.parent.mkdir(parents=True)
  binary.touch()
  monkeypatch.setenv("CMO_BUILD_DIR", "private-build" if relative else str(build))
  assert _native_conformance_binary() == binary


def test_native_conformance_lookup_rejects_a_missing_explicit_binary(
  tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
  monkeypatch.setitem(globals(), "REPO_ROOT", tmp_path)
  fallback = tmp_path / "build-workshop/ef_runtime_composition_conformance_test"
  fallback.parent.mkdir()
  fallback.touch()
  monkeypatch.setenv("CMO_BUILD_DIR", str(tmp_path / "missing-private-build"))
  with pytest.raises(RuntimeError, match="CMO_BUILD_DIR does not contain"):
    _native_conformance_binary()


@pytest.mark.static_check
def test_runtime_package_maturation_contracts_are_strict_and_owner_bounded() -> None:
  descriptor = json.loads(PACKAGE_DESCRIPTOR.read_text(encoding="utf-8"))
  overlay = json.loads(DEFAULT_OVERLAY.read_text(encoding="utf-8"))
  profile_bundle_path = PACKAGE / "profiles/default-compatibility.bundle.json"
  profile_bundle = json.loads(profile_bundle_path.read_text(encoding="utf-8"))
  pairs = (
    ("runtime_package.v1.schema.json", descriptor),
    ("runtime_configuration_overlay.v1.schema.json", overlay),
  )
  for schema_name, document in pairs:
    schema = json.loads((PACKAGE_CONTRACTS / schema_name).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(document)

  assert descriptor["package_id"] == "builtin.default_compatibility.package"
  assert descriptor["profile"] == {
    "profile_id": "builtin.default_compatibility",
    "profile_version": "1.0.0",
    "definition_dependency_id": "profile.definition",
    "bundle_dependency_id": "profile.bundle",
  }
  dependencies = {entry["dependency_id"]: entry for entry in descriptor["dependencies"]}
  assert set(dependencies) == {"profile.definition", "profile.bundle"}
  for dependency in dependencies.values():
    if dependency["kind"] == "repository_artifact":
      path = PACKAGE / dependency["path"]
      assert hashlib.sha256(path.read_bytes()).hexdigest() == dependency["sha256"]
  assert len(descriptor["overlays"]) == 1
  overlay_reference = descriptor["overlays"][0]
  assert hashlib.sha256(DEFAULT_OVERLAY.read_bytes()).hexdigest() == overlay_reference["sha256"]
  assert overlay_reference["overlay_id"] == overlay["overlay_id"]
  assert overlay["configuration_patch"] == {"seed": 42, "time_step_ns": 16666667}

  for artifact in profile_bundle["artifacts"].values():
    artifact_path = REPO_ROOT / artifact["path"]
    artifact_bytes = artifact_path.read_bytes()
    assert b"\r\n" not in artifact_bytes
    assert hashlib.sha256(artifact_bytes).hexdigest() == artifact["sha256"]

  forbidden_truth_keys = {
    "backend_request",
    "component_contributions",
    "provider_catalog",
    "provider_contributions",
    "system_contributions",
    "system_registration_order",
  }
  assert forbidden_truth_keys.isdisjoint(descriptor)
  assert forbidden_truth_keys.isdisjoint(overlay)


# These seven normative products retain exact pre-migration bytes. Provenance
# and diagnostics deliberately identify the maintained Python producer instead.
FROZEN_OUTPUTS = {
  "runtime_composition_request.v1.json": "default_runtime_composition_request.v1.json",
  "admitted_catalog_lock.v1.json": "default_admitted_catalog_lock.v1.json",
  "owner_authority_registry.v1.json": "owner_authority_registry.v1.json",
  "default_compatibility_manifest.requested.json": "default_compatibility_manifest.requested.json",
  "default_compatibility_manifest.resolved.json": "default_compatibility_manifest.resolved.json",
  "default_resolved_execution_plan.v1.json": "default_resolved_execution_plan.v1.json",
  "runtime_profile_projection.v1.json": "default_runtime_profile_projection.v1.json",
}


def _produce(output: Path, package: Path = PACKAGE_DESCRIPTOR, *extra: str) -> subprocess.CompletedProcess[str]:
  return subprocess.run(
    [sys.executable, "-S", "-B", "-m", "tools.maintenance.runtime_composition_artifacts",
     "produce", "--package", str(package), "--out", str(output), *extra],
    cwd=REPO_ROOT,
    check=False,
    capture_output=True,
    text=True,
  )


def _copy_inputs(resources: Path, artifacts: Path) -> tuple[Path, dict, Path, dict]:
  for name in ("packages", "profiles", "overlays"):
    shutil.copytree(PACKAGE / name, resources / name)
  package = resources / "packages" / PACKAGE_DESCRIPTOR.name
  descriptor = json.loads(package.read_bytes())
  bundle_path = resources / "profiles/default-compatibility.bundle.json"
  bundle = json.loads(bundle_path.read_bytes())
  for row in bundle["artifacts"].values():
    destination = artifacts / row["path"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPO_ROOT / row["path"], destination)
  return package, descriptor, bundle_path, bundle


@pytest.mark.parametrize("selected", ["descriptor", "definition", "bundle", "overlay", "member", "hardlink", "equal"])
def test_production_protects_selected_files_before_replacing_any_output(tmp_path: Path, selected: str) -> None:
  # All selected files and the replacement destination are private test copies.
  package, descriptor, bundle_path, bundle = _copy_inputs(tmp_path, tmp_path)
  dependencies = {row["dependency_id"]: row for row in descriptor["dependencies"]}
  bundle_ref = dependencies["profile.bundle"]

  output = tmp_path / "handoff"
  output.mkdir()
  (output / "runtime_composition_request.v1.json").write_bytes(b"prior request")
  collision = output / "producer_metadata.json"
  if selected == "descriptor":
    package = collision
  elif selected == "hardlink":
    try:
      collision.hardlink_to(package)
    except OSError:
      pytest.skip("Hard links are unavailable on this filesystem")
  else:
    if selected in {"member", "equal"}:
      ref = bundle["artifacts"]["authority_registry"]
      if selected == "equal":
        # Even an initially byte-identical product must remain independently replaceable.
        collision = output / "owner_authority_registry.v1.json"
    elif selected == "overlay":
      ref = descriptor["overlays"][0]
    else:
      ref = dependencies[f"profile.{selected}"]
    shutil.copyfile(tmp_path / ref["path"], collision)
    ref["path"] = collision.relative_to(tmp_path).as_posix()
    if selected in {"member", "equal"}:
      raw = composition_contract.pretty_json_text(bundle).encode("utf-8")
      bundle_path.write_bytes(raw)
      bundle_ref["sha256"] = hashlib.sha256(raw).hexdigest()
  package.write_bytes(composition_contract.pretty_json_text(descriptor).encode("utf-8"))
  roots = ("--resource-root", str(tmp_path), "--repo-root", str(tmp_path))
  # The same selection is valid at an independent destination under the same root.
  independent = tmp_path / "independent"
  control = _produce(independent, package, *roots)
  assert control.returncode == 0, control.stderr
  assert len(list(independent.iterdir())) == 10
  before = {p: p.read_bytes() for p in output.iterdir()}
  result = _produce(output, package, *roots)
  assert {p: p.read_bytes() for p in output.iterdir()} == before
  assert result.returncode == 1 and not result.stdout and "alias selected input" in result.stderr
  if selected == "hardlink":
    assert collision.samefile(package)


def test_production_replaces_only_the_independent_handoff(tmp_path: Path) -> None:
  out = tmp_path / "handoff"
  assert _produce(out).returncode == 0
  first = {p: p.read_bytes() for p in out.iterdir()}
  (out / "producer_metadata.json").write_bytes(b"prior producer")
  (out / "runtime_composition_request.v1.json").write_bytes(b"prior request")
  extra = out / "operator-note"
  extra.write_bytes(b"outside the ten-file selection")
  result = _produce(out)
  assert result.returncode == 0, result.stderr
  assert {p: p.read_bytes() for p in out.iterdir()} == {**first, extra: b"outside the ten-file selection"}


def test_python_producer_matches_frozen_owner_artifacts(tmp_path: Path) -> None:
  output = tmp_path / "default-profile"
  result = _produce(output)
  assert result.returncode == 0, result.stderr
  for output_name, fixture_name in FROZEN_OUTPUTS.items():
    assert (output / output_name).read_bytes() == (FIXTURES / fixture_name).read_bytes(), output_name
  assert len(list(output.iterdir())) == 10

  metadata = json.loads((output / "producer_metadata.json").read_bytes())
  lock = json.loads((output / "admitted_catalog_lock.v1.json").read_bytes())
  assert metadata["request_sha256"] == lock["request_sha256"]
  assert metadata["request_lock_binding"] == "validated"
  assert metadata["profile_projection_sha256"] == json.loads(
    (output / "runtime_profile_projection.v1.json").read_bytes()
  )["projection_sha256"]
  assert metadata["profile_bundle_sha256"] == hashlib.sha256(
    (PACKAGE / "profiles/default-compatibility.bundle.json").read_bytes()
  ).hexdigest()
  assert metadata["profile_definition_sha256"] == hashlib.sha256(
    (PACKAGE / "profiles/default-compatibility.definition.json").read_bytes()
  ).hexdigest()
  assert metadata["runtime_package_descriptor_sha256"] == hashlib.sha256(
    PACKAGE_DESCRIPTOR.read_bytes()
  ).hexdigest()
  assert metadata["runtime_package_id"] == "builtin.default_compatibility.package"
  assert metadata["runtime_package_version"] == "1.0.0"
  assert metadata["applied_configuration_overlays"] == [
    "builtin.default_compatibility.overlay.default"
  ]
  assert metadata["artifact_source"] == "repository_fixture_bundle"

  provenance = json.loads((output / "runtime_package_provenance.v1.json").read_bytes())
  diagnostics = json.loads((output / "runtime_package_diagnostics.v1.json").read_bytes())
  for schema_name, document in (
    ("runtime_package_provenance.v1.schema.json", provenance),
    ("runtime_package_diagnostics.v1.schema.json", diagnostics),
    ("runtime_package_producer_metadata.v1.schema.json", metadata),
  ):
    schema = json.loads((PACKAGE_CONTRACTS / schema_name).read_bytes())
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(document)
  provenance_payload = {
    key: value
    for key, value in provenance.items()
    if key not in {"canonical_json", "provenance_sha256"}
  }
  canonical_provenance = json.dumps(
    provenance_payload,
    ensure_ascii=False,
    separators=(",", ":"),
    sort_keys=True,
  )
  assert provenance["canonical_json"] == canonical_provenance
  assert provenance["provenance_sha256"] == hashlib.sha256(
    canonical_provenance.encode("utf-8")
  ).hexdigest()
  assert metadata["runtime_package_dependency_graph_sha256"] == provenance[
    "dependency_resolution"
  ]["graph_sha256"]
  assert metadata["runtime_package_provenance_sha256"] == provenance["provenance_sha256"]
  assert provenance["runtime_artifacts"] == {
    "request_sha256": metadata["request_sha256"],
    "lock_sha256": metadata["lock_sha256"],
    "profile_projection_sha256": metadata["profile_projection_sha256"],
  }
  assert provenance["producer"] == {
    "package_name": "python.simulation.composition",
    "python_implementation": platform.python_implementation(),
    "python_version": platform.python_version(),
    "unicode_database_version": unicodedata.unidata_version,
    "source_inventory": {
      name: hashlib.sha256((REPO_ROOT / name).read_bytes()).hexdigest()
      for name in SOURCE_INVENTORY_PATHS
    },
    "dependency_lock": None,
  }
  assert metadata["producer"] == "python"
  assert metadata["package"] == "python.simulation.composition"
  assert metadata["dependency_lock"] is None
  assert metadata["source_inventory"] == provenance["producer"]["source_inventory"]
  assert diagnostics["status"] == "ready_for_native_validation"
  assert diagnostics["summary"]["request_lock_binding"] == "validated"
  assert diagnostics["summary"]["provenance_sha256"] == provenance["provenance_sha256"]
  assert str(PACKAGE) not in json.dumps(diagnostics)

def test_producer_source_inventory_covers_executed_source_only_owner_closure():
  # Run outside pytest's imports/site dependencies. Check both the actual
  # pure producer and maintained graph generation path, not just the files a
  # hand-maintained inventory already names.
  script = """
from pathlib import Path
import sys
from python.simulation.composition import package
from python.simulation.composition.package_provenance import SOURCE_INVENTORY_PATHS
from tools.maintenance import runtime_composition_artifacts as cli

root = Path.cwd()
cli.package_outputs(cli.RESOURCE_ROOT / package.DEFAULT_DESCRIPTOR_PATH,
                    cli.RESOURCE_ROOT, cli.REPO_ROOT)
cli._maintained_products()
loaded = set()
for module in tuple(sys.modules.values()):
    filename = getattr(module, "__file__", None)
    if filename is not None:
        path = Path(filename).resolve()
        if path.is_file() and path.is_relative_to(root):
            loaded.add(path.relative_to(root).as_posix())
inventory = set(SOURCE_INVENTORY_PATHS)
assert loaded == {name for name in inventory if name.endswith(".py")}, (loaded-inventory, inventory-loaded)
assert inventory-loaded == {"src/core/engine/system_contribution_registry_rows.inc"}
"""
  result = subprocess.run(
    [sys.executable, "-S", "-B", "-c", script],
    cwd=REPO_ROOT, check=False, capture_output=True, text=True,
  )
  assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
  ("tamper", "diagnostic"),
  (
    ("descriptor_invalid_utf8", "not valid UTF-8 JSON"),
    ("descriptor_duplicate_key", "duplicate decoded object key"),
    ("descriptor_unsafe_path", "literal relative path"),
    ("descriptor_symlink_escape", "escapes its repository root"),
    ("missing_catalog_lock", "default_admitted_catalog_lock.v1.json"),
    ("raw_bundle_pin", "bundle artifact hash mismatch"),
    ("unowned_overlay", "configuration overlay introduces an unowned key"),
    ("request_manifest_join", "low-level manifest template does not match admitted request profile"),
    ("requested_missing_empty_field", "manifest owner admission failed"),
    ("projection_bool_integer", "profile projection owner admission failed"),
    ("projection_float_integer", "profile projection owner admission failed"),
    ("resolved_integer_bool", "resolved_plan"),
    ("resolved_resealed_reordered", "resolved manifest does not match the owner-derived fixture"),
  ),
)
def test_stdlib_producer_rejects_before_publication(
  tmp_path: Path, tamper: str, diagnostic: str,
) -> None:
  resources = tmp_path / "resources"
  artifacts = tmp_path / "repo-inputs"
  descriptor_path, descriptor, bundle_path, bundle = _copy_inputs(resources, artifacts)

  def rewrite(path: Path, value: dict) -> str:
    raw = composition_contract.pretty_json_text(value).encode("utf-8")
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()

  if tamper == "descriptor_invalid_utf8":
    descriptor_path.write_bytes(b"\xff")
  elif tamper == "descriptor_duplicate_key":
    # Reject duplicate decoded members before constructing the descriptor.
    descriptor_path.write_bytes(b'{"schema_version": "x", "\\u0073chema_version": "y"}')
  elif tamper == "descriptor_unsafe_path":
    descriptor["dependencies"][0]["path"] = "../outside.json"
    rewrite(descriptor_path, descriptor)
  elif tamper == "descriptor_symlink_escape":
    path = resources / "profiles/default-compatibility.definition.json"
    outside = tmp_path / "outside-definition.json"
    path.rename(outside)
    try:
      path.symlink_to(outside)
    except OSError:
      pytest.skip("Symlink creation is unavailable on this filesystem")
  elif tamper == "missing_catalog_lock":
    (artifacts / bundle["artifacts"]["catalog_lock"]["path"]).unlink()
  elif tamper == "raw_bundle_pin":
    path = artifacts / bundle["artifacts"]["resolved_manifest"]["path"]
    path.write_bytes(path.read_bytes() + b"\n")
  elif tamper == "unowned_overlay":
    ref = descriptor["overlays"][0]
    path = resources / ref["path"]
    overlay = json.loads(path.read_bytes())
    overlay["configuration_patch"]["unowned_slot"] = 1
    ref["sha256"] = rewrite(path, overlay)
    rewrite(descriptor_path, descriptor)
  else:
    artifact_name = (
      "profile_projection" if tamper.startswith("projection_") else
      "resolved_manifest" if tamper.startswith("resolved_") else
      "requested_manifest"
    )
    ref = bundle["artifacts"][artifact_name]
    path = artifacts / ref["path"]
    candidate = json.loads(path.read_bytes())
    if tamper == "request_manifest_join":
      candidate["composition_id"] = "attacker.other_composition"
    elif tamper == "requested_missing_empty_field":
      del candidate["providers"][0]["conflicts"]
    elif tamper == "resolved_integer_bool":
      candidate["manifest"]["evidence_policy"]["include_graph_hash"] = 1
    elif tamper == "resolved_resealed_reordered":
      candidate["system_registration_order"].reverse()
      candidate["resolved_manifest_sha256"] = composition_contract.canonical_sha256({
        key: value for key, value in candidate.items() if key != "resolved_manifest_sha256"
      })
    else:
      assert candidate["system_contributions"][0]["stage_order"] == 0
      candidate["system_contributions"][0]["stage_order"] = (
        False if tamper == "projection_bool_integer" else 0.0
      )
    # Re-pin both layers of raw bytes to exercise semantic admission, not
    # simply failure to match the old descriptor's hash.
    ref["sha256"] = rewrite(path, candidate)
    bundle_pin = rewrite(bundle_path, bundle)
    for dep in descriptor["dependencies"]:
      if dep["dependency_id"] == "profile.bundle":
        dep["sha256"] = bundle_pin
    rewrite(descriptor_path, descriptor)

  output = tmp_path / "output"
  output.mkdir()
  marker = output / "runtime_composition_request.v1.json"
  marker.write_bytes(b"prior output must survive admission failure")
  result = _produce(
    output, descriptor_path,
    "--resource-root", str(resources), "--repo-root", str(artifacts),
  )
  assert result.returncode != 0
  assert diagnostic in result.stderr
  assert list(output.iterdir()) == [marker]
  assert marker.read_bytes() == b"prior output must survive admission failure"


def test_native_conformance_seam_admits_handoff_and_rejects_tampered_artifacts(tmp_path: Path) -> None:
  binary = _native_conformance_binary()
  if binary is None:
    if os.environ.get("CI", "").lower() == "true":
      pytest.fail("CI lacks native composition conformance binary")
    pytest.skip("Native composition conformance binary is not available locally")

  output = tmp_path / "default-profile"
  produced = _produce(output)
  assert produced.returncode == 0, produced.stderr

  def run_conformance(
    lock_path: Path,
    requested_path: Path,
    resolved_path: Path,
    projection_path: Path | None = None,
    plan_path: Path | None = None,
  ) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
      [
        str(binary),
        str(output / "runtime_composition_request.v1.json"),
        str(lock_path),
        str(output / "owner_authority_registry.v1.json"),
        str(requested_path),
        str(resolved_path),
        str(projection_path or output / "runtime_profile_projection.v1.json"),
        *([str(plan_path)] if plan_path is not None else []),
      ],
      cwd=REPO_ROOT,
      check=False,
      capture_output=True,
      text=True,
    )

  def rewrite_projection_identity(candidate: dict, path: Path) -> None:
    payload = {
      key: value
      for key, value in candidate.items()
      if key not in {"canonical_json", "projection_sha256"}
    }
    canonical_json = json.dumps(
      payload,
      ensure_ascii=False,
      separators=(",", ":"),
      sort_keys=True,
    )
    candidate["canonical_json"] = canonical_json
    candidate["projection_sha256"] = hashlib.sha256(
      canonical_json.encode("utf-8")
    ).hexdigest()
    path.write_text(json.dumps(candidate, indent=2) + "\n", encoding="utf-8")

  # A local source-only test cannot stand in for this native seam. First
  # prove the actual seven-file handoff succeeds; the explicit binary gate
  # above makes absence a reported skip (or failure in CI), not a hidden
  # successful return from the source-only producer test.
  result = run_conformance(
    output / "admitted_catalog_lock.v1.json",
    output / "default_compatibility_manifest.requested.json",
    output / "default_compatibility_manifest.resolved.json",
    output / "runtime_profile_projection.v1.json",
    output / "default_resolved_execution_plan.v1.json",
  )
  assert result.returncode == 0, result.stderr
  assert "native projection and low-level manifest conformance passed" in result.stdout

  lock = json.loads((output / "admitted_catalog_lock.v1.json").read_text(encoding="utf-8"))
  lock["lock_version"] = "not-semver"
  tampered_lock = tmp_path / "tampered-lock.json"
  tampered_lock.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
  result = run_conformance(
    tampered_lock,
    output / "default_compatibility_manifest.requested.json",
    output / "default_compatibility_manifest.resolved.json",
  )
  assert result.returncode != 0
  assert "projection.invalid_version" in result.stderr

  requested = json.loads((output / "default_compatibility_manifest.requested.json").read_text(encoding="utf-8"))
  requested["backend_request"]["provider_id"] = "attacker.unadmitted"
  tampered_requested = tmp_path / "tampered-requested-manifest.json"
  tampered_requested.write_text(json.dumps(requested, indent=2) + "\n", encoding="utf-8")
  result = run_conformance(
    output / "admitted_catalog_lock.v1.json",
    tampered_requested,
    output / "default_compatibility_manifest.resolved.json",
  )
  assert result.returncode != 0
  assert "requested and resolved manifest payloads differ" in result.stderr

  profile_projection = json.loads(
    (output / "runtime_profile_projection.v1.json").read_text(encoding="utf-8")
  )
  profile_projection["compatibility_claims"][0] = "attacker.claim"
  tampered_projection = tmp_path / "tampered-profile-projection.json"
  tampered_projection.write_text(
    json.dumps(profile_projection, indent=2) + "\n", encoding="utf-8"
  )
  result = run_conformance(
    output / "admitted_catalog_lock.v1.json",
    output / "default_compatibility_manifest.requested.json",
    output / "default_compatibility_manifest.resolved.json",
    tampered_projection,
  )
  assert result.returncode != 0
  assert "profile projection compatibility claims mismatch" in result.stderr

  profile_projection = json.loads(
    (output / "runtime_profile_projection.v1.json").read_text(encoding="utf-8")
  )
  profile_projection["canonical_json"] = "{}"
  tampered_projection = tmp_path / "tampered-profile-canonical-json.json"
  tampered_projection.write_text(
    json.dumps(profile_projection, indent=2) + "\n", encoding="utf-8"
  )
  result = run_conformance(
    output / "admitted_catalog_lock.v1.json",
    output / "default_compatibility_manifest.requested.json",
    output / "default_compatibility_manifest.resolved.json",
    tampered_projection,
  )
  assert result.returncode != 0
  assert "profile projection canonical bytes mismatch" in result.stderr

  profile_projection = json.loads(
    (output / "runtime_profile_projection.v1.json").read_text(encoding="utf-8")
  )
  profile_projection["projection_sha256"] = "0" * 64
  tampered_projection = tmp_path / "tampered-profile-identity.json"
  tampered_projection.write_text(
    json.dumps(profile_projection, indent=2) + "\n", encoding="utf-8"
  )
  result = run_conformance(
    output / "admitted_catalog_lock.v1.json",
    output / "default_compatibility_manifest.requested.json",
    output / "default_compatibility_manifest.resolved.json",
    tampered_projection,
  )
  assert result.returncode != 0
  assert "profile projection identity mismatch" in result.stderr

  profile_projection = json.loads(
    (output / "runtime_profile_projection.v1.json").read_text(encoding="utf-8")
  )
  profile_projection["catalog_entries"].reverse()
  tampered_projection = tmp_path / "tampered-profile-catalog-order.json"
  rewrite_projection_identity(profile_projection, tampered_projection)
  result = run_conformance(
    output / "admitted_catalog_lock.v1.json",
    output / "default_compatibility_manifest.requested.json",
    output / "default_compatibility_manifest.resolved.json",
    tampered_projection,
  )
  assert result.returncode != 0
  assert "profile projection catalog admission mismatch" in result.stderr

  profile_projection = json.loads(
    (output / "runtime_profile_projection.v1.json").read_text(encoding="utf-8")
  )
  system_entry = next(
    entry for entry in profile_projection["catalog_entries"] if entry["category"] == "system"
  )
  system_entry["capabilities"].reverse()
  tampered_projection = tmp_path / "tampered-profile-capability-order.json"
  rewrite_projection_identity(profile_projection, tampered_projection)
  result = run_conformance(
    output / "admitted_catalog_lock.v1.json",
    output / "default_compatibility_manifest.requested.json",
    output / "default_compatibility_manifest.resolved.json",
    tampered_projection,
  )
  assert result.returncode != 0
  assert "profile projection catalog admission mismatch" in result.stderr

  request = json.loads((output / "runtime_composition_request.v1.json").read_text(encoding="utf-8"))
  request["requested_profile"]["profile_version"] = "2.0.0"
  lock = json.loads((output / "admitted_catalog_lock.v1.json").read_text(encoding="utf-8"))
  lock["request_sha256"] = request_contract.request_identity(request)
  normalized_lock = request_contract.normalize_lock(lock)
  lock_payload = {
    key: value for key, value in normalized_lock.items()
    if key not in {"canonical_json", "lock_sha256"}
  }
  lock["canonical_json"] = composition_contract.canonical_json_bytes(lock_payload).decode("utf-8")
  lock["lock_sha256"] = composition_contract.canonical_sha256(lock_payload)
  requested = json.loads(
    (output / "default_compatibility_manifest.requested.json").read_text(encoding="utf-8")
  )
  requested["requested_profile"]["profile_version"] = "2.0.0"
  requested = composition_contract.normalize_manifest(requested)
  resolved = composition_contract.resolve_manifest(requested)
  profile_projection = json.loads(
    (output / "runtime_profile_projection.v1.json").read_text(encoding="utf-8")
  )
  profile_projection["requested_profile"]["profile_version"] = "2.0.0"
  profile_projection["request_sha256"] = lock["request_sha256"]
  profile_projection["lock_sha256"] = lock["lock_sha256"]
  tampered_request = tmp_path / "tampered-profile-version-request.json"
  tampered_lock = tmp_path / "tampered-profile-version-lock.json"
  tampered_requested = tmp_path / "tampered-profile-version-requested.json"
  tampered_resolved = tmp_path / "tampered-profile-version-resolved.json"
  tampered_projection = tmp_path / "tampered-profile-version-projection.json"
  tampered_request.write_text(json.dumps(request, indent=2) + "\n", encoding="utf-8")
  tampered_lock.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
  tampered_requested.write_text(json.dumps(requested, indent=2) + "\n", encoding="utf-8")
  tampered_resolved.write_text(json.dumps(resolved, indent=2) + "\n", encoding="utf-8")
  rewrite_projection_identity(profile_projection, tampered_projection)
  result = subprocess.run(
    [
      str(binary),
      str(tampered_request),
      str(tampered_lock),
      str(output / "owner_authority_registry.v1.json"),
      str(tampered_requested),
      str(tampered_resolved),
      str(tampered_projection),
    ],
    cwd=REPO_ROOT,
    check=False,
    capture_output=True,
    text=True,
  )
  assert result.returncode != 0
  assert "profile" in result.stderr

  resolved = json.loads((output / "default_compatibility_manifest.resolved.json").read_text(encoding="utf-8"))
  resolved["resolved_manifest_sha256"] = "0" * 64
  tampered_resolved = tmp_path / "tampered-resolved-manifest.json"
  tampered_resolved.write_text(json.dumps(resolved, indent=2) + "\n", encoding="utf-8")
  result = run_conformance(
    output / "admitted_catalog_lock.v1.json",
    output / "default_compatibility_manifest.requested.json",
    tampered_resolved,
  )
  assert result.returncode != 0


  # A valid plan must not conceal a tampered separately supplied resolved
  # artifact when the test-only executable consumes all seven owner products.
  result = run_conformance(
    output / "admitted_catalog_lock.v1.json",
    output / "default_compatibility_manifest.requested.json",
    tampered_resolved,
    plan_path=output / "default_resolved_execution_plan.v1.json",
  )
  assert result.returncode != 0
  assert "closed execution plan owner inputs differ" in result.stderr

  # Exercise the production seven-input executable handoff, not only the
  # legacy direct low-level compatibility seam above.
  closed_plan = json.loads((output / "default_resolved_execution_plan.v1.json").read_bytes())
  closed_plan["owner_inputs"]["requested_manifest"]["backend_request"]["provider_id"] = "attacker.unadmitted"
  tampered_plan = tmp_path / "tampered-closed-plan.json"
  tampered_plan.write_text(json.dumps(closed_plan), encoding="utf-8")
  result = subprocess.run(
    [
      str(binary),
      str(output / "runtime_composition_request.v1.json"),
      str(output / "admitted_catalog_lock.v1.json"),
      str(output / "owner_authority_registry.v1.json"),
      str(output / "default_compatibility_manifest.requested.json"),
      str(output / "default_compatibility_manifest.resolved.json"),
      str(output / "runtime_profile_projection.v1.json"),
      str(tampered_plan),
    ],
    cwd=REPO_ROOT,
    check=False,
    capture_output=True,
    text=True,
  )
  assert result.returncode != 0
