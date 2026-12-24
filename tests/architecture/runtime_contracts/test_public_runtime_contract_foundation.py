from __future__ import annotations

import pytest

import re
from pathlib import Path
import subprocess

from tools.maintenance.dto_schema.generate import load_schemas
from tools.maintenance.dto_schema.model import DtoSchema, Field
from tools.maintenance.dto_schema.schemas.runtime_contracts import (
  ASCII_FILE_HEADER,
  PUBLIC_RUNTIME_CONTRACT_CPP_TYPES,
  validate_public_runtime_contract_schema,
)


REPO_ROOT = Path(__file__).resolve().parents[3]
PUBLIC_HEADER = (
  REPO_ROOT
  / "include"
  / "echelon_forge"
  / "runtime_contracts"
  / "runtime_identity.h"
)
PUBLIC_SCHEMA_PREFIX = "include/echelon_forge/runtime_contracts/detail/"


def _text(path: Path) -> str:
  return path.read_text(encoding="utf-8")


def _public_identity_schemas():
  return tuple(
    schema
    for _, schema in load_schemas()
    if schema.output_path.startswith(PUBLIC_SCHEMA_PREFIX)
  )


@pytest.mark.static_check
def test_public_identity_header_is_versioned_and_engine_independent() -> None:
  header = _text(PUBLIC_HEADER)
  includes = re.findall(r'^\s*#\s*include\s+([<"][^>"]+[>"])', header, re.MULTILINE)
  standard_includes = {value for value in includes if value.startswith("<c") or value == "<type_traits>"}
  generated_includes = {
    f"<{schema.output_path.removeprefix('include/')}>"
    for schema in _public_identity_schemas()
  }

  assert standard_includes == {"<cstddef>", "<cstdint>", "<type_traits>"}
  assert generated_includes == set(includes) - standard_includes
  assert "namespace echelon_forge::runtime_contracts::v1" in header
  assert "kRuntimeIdentityContractGeneration = 1" in header

  for forbidden in (
    "components/",
    "core/",
    "runtime/facade/",
    "flecs",
    "nlohmann",
    "nanobind",
    "std::string",
    "std::vector",
    "void *",
  ):
    assert forbidden not in header


@pytest.mark.static_check
def test_registered_schema_is_the_single_public_field_list_owner() -> None:
  header = _text(PUBLIC_HEADER)
  schemas = _public_identity_schemas()
  schema_names = {schema.name for schema in schemas}

  assert schema_names == {
    "runtime_identity_128",
    "runtime_host_identity",
    "runtime_incarnation_ref",
    "runtime_world_ref",
    "runtime_entity_ref",
    "runtime_episode_ref",
    "runtime_request_ref",
    "runtime_result_ref",
  }
  for schema in schemas:
    generated_path = REPO_ROOT / schema.output_path
    assert generated_path.is_file()

  result_schema = next(schema for schema in schemas if schema.name == "runtime_result_ref")
  assert tuple(field.name for field in result_schema.fields) == ("request",)
  assert all(field.name != "result_sequence" for schema in schemas for field in schema.fields)


def test_public_schema_type_allowlist_rejects_raw_pointer_injection() -> None:
  for schema in _public_identity_schemas():
    assert all(
      field.cpp_type in PUBLIC_RUNTIME_CONTRACT_CPP_TYPES
      for field in schema.fields
    )

  malicious = DtoSchema(
    name="malicious_public_pointer",
    output_path="include/echelon_forge/runtime_contracts/detail/malicious.inc",
    fields=(
      Field("engine_address", "void *", "{}", "EF_RUNTIME_MALICIOUS_FIELD"),
    ),
    file_header=ASCII_FILE_HEADER,
    file_footer="\n#undef EF_RUNTIME_MALICIOUS_FIELD\n",
  )
  try:
    validate_public_runtime_contract_schema(malicious)
  except ValueError as exc:
    assert "engine_address:void *" in str(exc)
  else:
    raise AssertionError("public runtime contract accepted a raw pointer field")

  include_injection = DtoSchema(
    name="malicious_public_include",
    output_path="include/echelon_forge/runtime_contracts/detail/malicious.inc",
    fields=(
      Field("identity", "std::uint64_t", "0", "EF_RUNTIME_MALICIOUS_FIELD"),
    ),
    file_header=(
      ASCII_FILE_HEADER
      + '#include "../../../../src/runtime/contracts/world_batch_contracts.h"\n'
    ),
    file_footer="\n#undef EF_RUNTIME_MALICIOUS_FIELD\n",
  )
  try:
    validate_public_runtime_contract_schema(include_injection)
  except ValueError as exc:
    assert "closed ASCII header" in str(exc)
  else:
    raise AssertionError("public runtime contract accepted an include injection")


def test_generated_boundary_verifier_rejects_link_include_source_and_install_drift(
  tmp_path: Path,
) -> None:
  verifier = REPO_ROOT / "cmake" / "verify_runtime_contracts_boundary.cmake"
  expected_include = (tmp_path / "include").as_posix()
  clean_manifest = (
    "type=STATIC_LIBRARY\n"
    "links=\n"
    "interface_links=\n"
    f"includes={expected_include}\n"
    f"interface_includes={expected_include}\n"
    "sources=include/runtime_identity.h|src/runtime_identity.cpp\n"
  )

  cases = {
    "clean": (clean_manifest, "# clean root\n", "# clean child\n", True),
    "direct_link": (
      clean_manifest.replace("links=\n", "links=ef_core\n"), "# clean\n", "# clean\n", False,
    ),
    "interface_include": (
      clean_manifest.replace(
        f"interface_includes={expected_include}",
        "interface_includes=D:/private/src",
      ),
      "# clean\n", "# clean\n", False,
    ),
    "source_graph": (
      clean_manifest.replace(
        "sources=include/runtime_identity.h|src/runtime_identity.cpp",
        "sources=src/runtime_identity.cpp|src/ef_facade_adapter.cpp",
      ),
      "# clean\n", "# clean\n", False,
    ),
    "root_install_graph": (clean_manifest, "# install ef_runtime_contracts\n", "# clean\n", False),
    "child_install_graph": (clean_manifest, "# clean\n", "# install ef_runtime_contracts\n", False),
    "child_header_install": (
      clean_manifest, "# clean\n", "# install echelon_forge/runtime_contracts/header.h\n", False,
    ),
    "child_package_install": (
      clean_manifest, "# clean\n", "# install EchelonForgeRuntimeContracts\n", False,
    ),
    "missing_child_install_graph": (clean_manifest, "# clean\n", None, False),
  }
  for case_name, (manifest_text, install_text, child_install_text, valid) in cases.items():
    manifest = tmp_path / f"{case_name}.manifest.txt"
    install_script = tmp_path / f"{case_name}.install.cmake"
    child_install_script = tmp_path / f"{case_name}.child.install.cmake"
    manifest.write_text(manifest_text, encoding="utf-8")
    install_script.write_text(install_text, encoding="utf-8")
    if child_install_text is not None:
      child_install_script.write_text(child_install_text, encoding="utf-8")
    result = subprocess.run(
      [
        "cmake",
        f"-DMANIFEST={manifest}",
        f"-DINSTALL_SCRIPTS={install_script};{child_install_script}",
        f"-DEXPECTED_INCLUDE_ROOT={expected_include}",
        "-P",
        str(verifier),
      ],
      cwd=REPO_ROOT,
      check=False,
      capture_output=True,
      text=True,
    )
    assert (result.returncode == 0) is valid, f"{case_name}: {result.stderr}"
