"""Common Host declarations import without an engine and allocate nothing."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[3]


def test_consumer_host_contract_is_stdlib_and_does_not_allocate_authority(tmp_path):
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", """
import sys
sys.path.insert(0, sys.argv[1])
from echelon_forge_sdk.contracts.consumer_host import (
    ConsumerHost, ConsumerHostAccess, ConsumerSession, ConsumerOperationAccess, ConsumerOperationStatus,
    ConsumerRefusal, ConsumerRefusalReason, ConsumerServiceSelection, SelectedReadService, SelectedReadSession,
)
for held in (ConsumerHost, ConsumerHostAccess, ConsumerSession, ConsumerOperationAccess,
             ConsumerOperationStatus, SelectedReadService, SelectedReadSession):
    try:
        held()
    except TypeError:
        pass
    else:
        raise AssertionError(f"{held.__name__}: unexpected concrete capability")
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
selection = ConsumerServiceSelection(ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS, "view", "1")
assert selection.matches(ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS, contract_ref="view", contract_version="1")
assert not selection.matches("world_entity_access", contract_ref="view", contract_version="1")
assert not selection.matches(ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS, contract_ref="view", contract_version="2")
for inputs in (("world_entity_access", "view", "1"),
               (ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS, "", "1")):
    try:
        ConsumerServiceSelection(*inputs)
    except (TypeError, ValueError):
        pass
    else:
        raise AssertionError("unchecked service selector")
assert "ef_py" not in sys.modules
assert "python.simulation" not in sys.modules
refusal = ConsumerRefusal(ConsumerRefusalReason.UNIMPLEMENTED)
assert refusal.reason is ConsumerRefusalReason.UNIMPLEMENTED
assert str(refusal) == "unimplemented"
try:
    ConsumerRefusal("unimplemented")
except TypeError:
    pass
else:
    raise AssertionError("unchecked refusal reason")
""", str(_ROOT)],
        cwd=tmp_path, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
