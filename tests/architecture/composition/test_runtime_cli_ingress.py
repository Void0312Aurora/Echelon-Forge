"""The maintained explicit validation commands must not discard duplicate raw keys."""
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "tests/architecture/composition/fixtures"


@pytest.mark.parametrize(("module", "argument", "fixture", "duplicate", "extra"), [
    ("simulation_composition_contract", "--manifest",
     "default_compatibility_manifest.requested.json", "composition_id", ()),
    ("runtime_composition_projection_contract", "--lock",
     "default_admitted_catalog_lock.v1.json", "lock_version",
     ("--request", str(FIXTURES / "default_runtime_composition_request.v1.json"))),
    ("runtime_profile_projection_contract", "--projection",
     "default_runtime_profile_projection.v1.json", "projection_version", ()),
    ("runtime_resolved_plan_contract", "--plan",
     "default_resolved_execution_plan.v1.json", "plan_sha256", ()),
    ("runtime_composition_evidence_contract", "--evidence",
     "default_runtime_composition_evidence.v1.json", "evidence_sha256", ()),
])
def test_explicit_runtime_validation_rejects_duplicate_raw_members(
    tmp_path, module, argument, fixture, duplicate, extra,
):
    raw = (FIXTURES / fixture).read_text(encoding="utf-8")
    assert f'"{duplicate}"' in raw
    tampered = tmp_path / fixture
    tampered.write_text(raw.replace("{", '{"' + duplicate + '":"bad",', 1), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-S", "-B", "-m", "tools.maintenance." + module,
         "validate", argument, str(tampered), *extra],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert result.returncode != 0
    assert "duplicate decoded object key" in result.stdout + result.stderr
