"""Portable source namespace boundary and complete module import closure."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from tools.architecture.dependency_inventory import python_inventory


_ROOT = Path(__file__).resolve().parents[3]


def test_portable_source_namespace_has_one_canonical_owner():
    modules, _, _, _ = python_inventory(_ROOT)
    assert "echelon_forge_sdk" in modules
    assert "echelon_forge_sdk.composition.identity" in modules
    assert "echelon_forge_sdk.contracts.runtime_identity_projection" in modules
    assert "echelon_forge_sdk.client.offline" in modules
    # These internal former owner paths have no maintained external import
    # obligation. There must be no copy, vendor fallback, or duplicate class.
    assert not any(
        name == prefix or name.startswith(prefix + ".")
        for name in modules
        for prefix in (
            "python.composition",
            "python.consumer_sdk",
            "python.runtime_contracts.consumer_capabilities",
            "python.runtime_contracts.consumer_host",
            "python.runtime_contracts.consumer_services",
            "python.runtime_contracts.runtime_identity_artifact_files",
            "python.runtime_contracts.runtime_identity_projection",
        )
    )
    assert "python.runtime_contracts.authority" in modules
    assert "python.runtime_contracts.run_receipt" in modules


def test_all_portable_modules_import_from_relocated_sdk_source_without_ef(tmp_path):
    # Whole SDK closure, not just the offline client's selected subset.
    # Independent installed archive qualification is a separate boundary.
    isolated = tmp_path / "portable"
    for path in (_ROOT / "echelon_forge_sdk").rglob("*.py"):
        target = isolated / path.relative_to(_ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", """
import importlib
from pathlib import Path
import pkgutil
import sys

root = Path(sys.argv[1]).resolve(strict=True)
sys.path.insert(0, str(root))
paths = tuple(sys.path)
startup = frozenset(sys.modules)
assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
import echelon_forge_sdk as sdk
discovered = {
    name for _, name, _ in pkgutil.walk_packages(sdk.__path__, sdk.__name__ + ".")
}
for name in sorted(discovered):
    importlib.import_module(name)
assert {"echelon_forge_sdk.composition.identity",
        "echelon_forge_sdk.contracts.runtime_identity_projection",
        "echelon_forge_sdk.contracts.consumer_services",
        "echelon_forge_sdk.client.offline",
        "echelon_forge_sdk.client.transport"} <= discovered
assert tuple(sys.path) == paths
for name, module in sys.modules.items():
    if name == sdk.__name__ or name.startswith(sdk.__name__ + "."):
        assert Path(module.__file__).resolve(strict=True).is_relative_to(root), name
    elif name not in startup:
        assert name.split(".", 1)[0] in sys.stdlib_module_names, name
        location = getattr(module, "__file__", None)
        assert location is None or not Path(location).resolve().is_relative_to(root), name
""", str(isolated)],
        cwd=tmp_path, capture_output=True, check=False, timeout=30,
    )
    assert result.returncode == 0, result.stderr
