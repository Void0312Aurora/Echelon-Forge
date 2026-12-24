"""Held common host declarations import without an engine and allocate nothing."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[3]


def test_held_consumer_host_contract_is_stdlib_and_does_not_allocate_authority(tmp_path):
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", """
import sys
sys.path.insert(0, sys.argv[1])
from python.runtime_contracts.consumer_host import (
    ConsumerHost, ConsumerSession, ConsumerOperationAccess, ConsumerOperationStatus,
    ConsumerRefusal, ConsumerRefusalReason, SelectedReadService,
)
for held in (ConsumerHost, ConsumerSession, ConsumerOperationAccess,
             ConsumerOperationStatus, SelectedReadService):
    try:
        held()
    except TypeError:
        pass
    else:
        raise AssertionError(f"{held.__name__}: unexpected concrete capability")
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
