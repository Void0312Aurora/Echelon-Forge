"""Portable metadata recovery is a detached shape, not a journal or live read."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys


_ROOT = Path(__file__).resolve().parents[3]


def test_read_attempt_metadata_contract_has_no_persistence_or_owner_dependency(tmp_path):
    result = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", """
import sys
sys.path.insert(0, sys.argv[1])
from dataclasses import replace
from uuid import UUID
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusalReason, ConsumerServiceSelection
from echelon_forge_sdk.contracts.consumer_operations import (
    LocalReadAttemptRef, LocalReadAttemptMetadata, LocalReadAttemptState as State,
    LocalReadAttemptRecoveryAccess, LocalReadAttemptStatus,
)
selection = ConsumerServiceSelection(ConsumerCapabilityFamily.RESOURCES_CONTENT, "view", "1")
old = LocalReadAttemptRef(UUID(int=1), selection, "key")
assert old.journal_id is None
assert LocalReadAttemptStatus(old, State.READ_RETURNED, "label").reading is None
reference = replace(old, journal_id=UUID(int=2))
returned = LocalReadAttemptMetadata(reference, State.READ_RETURNED, "label")
assert not hasattr(returned, "reading") and not hasattr(returned, "refusal_diagnostic")
assert LocalReadAttemptMetadata(reference, State.NOT_RETAINED, None).correlation is None
refused = LocalReadAttemptMetadata(reference, State.READ_REFUSED, "label", ConsumerRefusalReason.OWNER_REFUSED)
assert refused.refusal_reason is ConsumerRefusalReason.OWNER_REFUSED
for invalid in (
    lambda: LocalReadAttemptRecoveryAccess(),
    lambda: replace(old, journal_id="not a UUID"),
    lambda: replace(returned, reference=old),
    lambda: replace(returned, state=State.INVOKING),
    lambda: replace(returned, correlation=None),
    lambda: replace(returned, state=State.READ_REFUSED),
    lambda: replace(refused, state=State.READ_RETURNED),
):
    try:
        invalid()
    except (TypeError, ValueError):
        pass
    else:
        raise AssertionError("unchecked metadata shape or concrete recovery allocator")
assert "ef_py" not in sys.modules
assert "python.simulation" not in sys.modules
assert "sqlite3" not in sys.modules
""", str(_ROOT)], cwd=tmp_path, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr


def test_nonjournal_host_does_not_require_optional_sqlite_extension(tmp_path):
    result = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", """
import sys
from importlib.abc import MetaPathFinder
class DenySQLite(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.partition('.')[0] in ('sqlite3', '_sqlite3'):
            raise ModuleNotFoundError(fullname)
        return None
sys.meta_path.insert(0, DenySQLite())
sys.path.insert(0, sys.argv[1])
from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily
from echelon_forge_sdk.contracts.consumer_host import ConsumerServiceSelection
from python.simulation.consumer_host import EmbeddedReadBinding
selection = ConsumerServiceSelection(ConsumerCapabilityFamily.RESOURCES_CONTENT, 'view', '1')
# Only exercise option-free binding construction, not a fabricated Owner read.
binding = EmbeddedReadBinding(selection, lambda: None, retained_read_limit=1)
assert binding.attempt_journal is None and 'sqlite3' not in sys.modules
""", str(_ROOT)], cwd=tmp_path, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
