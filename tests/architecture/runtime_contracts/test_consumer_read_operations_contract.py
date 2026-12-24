"""Local tracked-read contracts are detached stdlib facts, not authority."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[3]


def test_local_read_status_contract_in_isolation(tmp_path):
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", """
import sys
sys.path.insert(0, sys.argv[1])
from dataclasses import replace
from uuid import UUID
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import (
    ConsumerHostSelectionAccess, ConsumerRefusalReason, ConsumerServiceSelection,
)
from echelon_forge_sdk.contracts.consumer_operations import (
    LocalReadAttemptRef, LocalReadAttemptState as State, LocalReadAttemptStatus, SelectedReadOperationAccess,
)
selection = ConsumerServiceSelection(ConsumerCapabilityFamily.WORLD_ENTITY_ACCESS, "test", "1")
reference = LocalReadAttemptRef(UUID(int=1), selection, "caller key")
prepared = LocalReadAttemptStatus(reference, State.PREPARED, "caller label")
returned = replace(prepared, state=State.READ_RETURNED)
unknown = LocalReadAttemptStatus(reference, State.NOT_RETAINED, None)
assert returned.reading is unknown.reading is None
assert returned.state is not unknown.state
refused = replace(prepared, state=State.READ_REFUSED, refusal_reason=ConsumerRefusalReason.OWNER_REFUSED)
assert refused.refusal_reason is ConsumerRefusalReason.OWNER_REFUSED
for invalid in (
    lambda: SelectedReadOperationAccess(),
    lambda: ConsumerHostSelectionAccess(),
    lambda: replace(reference, session_scope="not a UUID"),
    lambda: replace(reference, selection="not a selection"),
    lambda: replace(reference, idempotency_key="  "),
    lambda: replace(reference, idempotency_key="a" * 129),
    lambda: replace(prepared, state="prepared"),
    lambda: replace(prepared, reference="not a reference"),
    lambda: replace(prepared, correlation=None),
    lambda: replace(prepared, state=State.NOT_RETAINED),
    lambda: replace(prepared, reading="not read yet"),
    lambda: replace(prepared, state=State.READ_REFUSED),
    lambda: replace(refused, state=State.CANCELLED_BEFORE_READ),
    lambda: replace(refused, refusal_reason="owner_refused"),
    lambda: replace(refused, refusal_diagnostic=1),
    lambda: replace(returned, refusal_diagnostic="unexpected error"),
    lambda: replace(returned, refusal_diagnostic=None),
):
    try:
        invalid()
    except (ValueError, TypeError):
        pass
    else:
        raise AssertionError("unchecked local status shape or concrete access protocol")
assert "ef_py" not in sys.modules
assert "python.simulation" not in sys.modules
assert "echelon_forge_sdk.client" not in sys.modules
""", str(_ROOT)],
        cwd=tmp_path, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
