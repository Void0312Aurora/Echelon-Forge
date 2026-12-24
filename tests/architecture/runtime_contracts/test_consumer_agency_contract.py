"""Pure detached scoped Agency admission descriptions, never owner capabilities."""

from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest

from echelon_forge_sdk.composition.declarations import ContentPin
from echelon_forge_sdk.contracts.consumer_agency import (
    AGENCY_MEMBER_ADMISSION_SERVICE,
    ActionContractDescription,
    AgencyMemberAdmissionEvidence,
    AgencyMemberAdmissionState,
    AgencyMemberSource,
    ObservationContractDescription,
    ObservationFieldDescription,
)
from echelon_forge_sdk.contracts.consumer_host import LocalOwnerScopeRef, LocalOwnerServiceSelection
from echelon_forge_sdk.contracts.runtime_identity_projection import DIGEST_PROFILE


def _source():
    return AgencyMemberSource(
        LocalOwnerServiceSelection(LocalOwnerScopeRef(uuid4(), uuid4()), AGENCY_MEMBER_ADMISSION_SERVICE),
        uuid4(), "member", 2, ContentPin(DIGEST_PROFILE, "a" * 64), ContentPin(DIGEST_PROFILE, "b" * 64),
    )


def test_exact_scope_and_static_typed_descriptors_not_authority():
    field = ObservationFieldDescription("temperature", "float64", (), "kelvin", "agent_observation", None)
    observation = ObservationContractDescription("neutral-view", 1, 0, (field,), (), False, None, None)
    action = ActionContractDescription("neutral-output", 1, 0, 0, "neutral", "window")
    evidence = AgencyMemberAdmissionEvidence(
        _source(), "policy", "1", "role", "neutral", "schema", "checkpoint", "owner",
        True, "running", 0.25, observation, action,
    )
    assert evidence.admission_state is AgencyMemberAdmissionState.CURRENT_ADMITTED
    assert replace(evidence.source, owner_generation=uuid4()) != evidence.source
    assert replace(evidence.source, scope=replace(evidence.source.scope, scope=LocalOwnerScopeRef(uuid4(), uuid4()))) != (
        evidence.source
    )
    for value in (evidence, evidence.source, evidence.observation, evidence.action):
        for attr in ("roster", "member_ref", "model", "binding", "grant", "submit", "decide", "read_observation"):
            assert not hasattr(value, attr)
    with pytest.raises(FrozenInstanceError):
        evidence.role_id = "other"
    with pytest.raises(ValueError, match="positive"):
        replace(evidence.source, reset_index=0)
    with pytest.raises(ValueError, match="pins"):
        replace(evidence.source, artifact_pin=ContentPin("other", "b" * 64))
    with pytest.raises(ValueError, match="duplicate"):
        replace(observation, optional=(field,))
    with pytest.raises(ValueError, match="paired"):
        replace(observation, admitted_view_ref="neutral-view")
    with pytest.raises(ValueError, match="required owner"):
        replace(observation, requires_owner_input=True)
    with pytest.raises(ValueError, match="declared view"):
        replace(observation, admitted_view_ref="foreign", admitted_view_schema_version="1.0")
    assert replace(observation, requires_owner_input=True, admitted_view_ref="neutral-view",
                   admitted_view_schema_version="1.0").requires_owner_input
    with pytest.raises(ValueError, match="nonnegative"):
        replace(field, shape=(True,))
    with pytest.raises(ValueError, match="source layer"):
        replace(field, source_layer="private")
    with pytest.raises(ValueError, match="timing"):
        replace(action, timing="undeclared")
    with pytest.raises(ValueError, match="status"):
        replace(evidence, scheduler_status="closed")
    with pytest.raises(ValueError, match="period"):
        replace(evidence, scheduler_decision_period_s=float("inf"))


def test_pure_agency_contract_imports_without_owner_or_native():
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", """
import sys
sys.path.insert(0, sys.argv[1])
from echelon_forge_sdk.contracts.consumer_agency import AGENCY_MEMBER_ADMISSION_SERVICE, AgencyMemberAdmissionEvidence
assert AGENCY_MEMBER_ADMISSION_SERVICE.family.value == "agency_policy_tasking"
assert not any(name == "ef_py" or name == "python" or name.startswith("python.") for name in sys.modules)
""", str(Path(__file__).resolve().parents[3])],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
