"""Independent guards for engine registration declaration ownership."""

import re

import pytest

from python.simulation.composition import manifest
from python.simulation.composition._native_registry_metadata_generated import REGISTRY_METADATA
from python.simulation.composition.registry_metadata import (
  RegistryCensusError,
  parse_registry_metadata,
  render_registry_metadata,
)
from tools.maintenance import generate_engine_registration_metadata as generator
from tools.maintenance import mechanism_reference_composition as reference


SOURCE = generator.REGISTRY_SOURCE_PATH.read_text(encoding="utf-8")


@pytest.mark.static_check
def test_engine_owned_metadata_is_exactly_the_packaged_projection() -> None:
  metadata = parse_registry_metadata(SOURCE)
  assert metadata == REGISTRY_METADATA
  assert generator.OUTPUT_PATH.read_bytes() == render_registry_metadata(metadata).encode("utf-8")

  registrar = generator.REGISTRY_SOURCE_PATH.with_name("system_contribution_registry.cpp").read_text(
    encoding="utf-8"
  )
  assert '#include "system_contribution_registry_rows.inc"' in registrar
  for family in (
    "EF_DEFAULT_COMPONENT_CONTRIBUTIONS", "EF_DEFAULT_SYSTEM_CONTRIBUTIONS",
    "EF_KERNEL_SYSTEM_CONTRIBUTIONS", "EF_REFERENCE_COMPONENT_CONTRIBUTIONS",
    "EF_REFERENCE_SYSTEM_CONTRIBUTIONS",
  ):
    assert f"#define {family}(X)" in SOURCE
    assert f"#define {family}(X)" not in registrar
    assert re.search(rf"\b{family}\(EF_\w+_ROW\)", registrar)


@pytest.mark.static_check
def test_raw_manifest_values_preserve_legacy_presentation_not_just_normalized_artifacts() -> None:
  # Frozen digests from source before the engine metadata extraction. Set
  # normalization would hide the historical raw presentation-order difference.
  assert manifest.canonical_sha256(manifest.default_compatibility_manifest()) == (
    "9f0a275089f410871cd47cd4505452947e5fbb6d3df2e2480f24651746c5da07"
  )
  assert manifest.canonical_sha256(reference.mechanism_reference_manifest()) == (
    "6297f70d3c63974413dde864efe4cc71f622c527e504356d64b586e46c0db5d6"
  )
  for path, text in reference.generated_artifacts(registry_metadata=REGISTRY_METADATA).items():
    assert path.read_bytes() == text.encode("utf-8")


def test_metadata_parser_rejects_old_discovery_and_missing_or_malformed_rows() -> None:
  registrar = generator.REGISTRY_SOURCE_PATH.with_name("system_contribution_registry.cpp")
  with pytest.raises(ValueError, match="exactly the five owner macros"):
    parse_registry_metadata(registrar.read_text(encoding="utf-8"))
  with pytest.raises(ValueError, match="malformed native contribution row"):
    parse_registry_metadata(SOURCE.replace("    X(", "    Y(", 1))
  # Remove a complete row (with continuation) rather than hide a malformed one.
  dropped = re.sub(r"(?m)^    X\([^\n]*\)\s*\\\n", "", SOURCE, count=1)
  assert dropped != SOURCE
  with pytest.raises(RegistryCensusError, match="registry census is 93 components") as error:
    parse_registry_metadata(dropped)
  assert "tools.maintenance.runtime_composition_artifacts generate" in str(error.value)
  assert "closure and host-batch reference" not in str(error.value)
  duplicate = SOURCE.replace(
    'X(Velocity, "Velocity",', 'X(Velocity, "Transform",', 1
  )
  assert duplicate != SOURCE
  with pytest.raises(ValueError, match="duplicate native contribution metadata identifier"):
    parse_registry_metadata(duplicate)


def test_repository_authoring_rejects_stale_generated_metadata(monkeypatch, tmp_path) -> None:
  monkeypatch.setattr(generator, "OUTPUT_PATH", tmp_path / "stale.py")
  with pytest.raises(ValueError, match="stale engine registration metadata"):
    generator.checked_registry_metadata()
  generator.OUTPUT_PATH.write_text("# stale\n", encoding="utf-8")
  with pytest.raises(ValueError, match="stale engine registration metadata"):
    generator.checked_registry_metadata()
