"""The source-ownership diagnostic follows actual imports, not filename guesses."""
from pathlib import Path

import pytest

from tests.architecture.build_system.consumer_distribution_ownership_probe import (
    inspect_consumer_source_ownership,
)


def _write(root: Path, relative: str, text: str = "") -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _incumbent_sources(root: Path) -> None:
    # An actual import graph (including implicit initializers and deferred
    # imports), not a list of hypothetical module names in a fake wheel.
    for name in ("python", "python/composition", "python/consumer_sdk", "python/runtime_contracts"):
        _write(root, f"{name}/__init__.py")
    _write(root, "python/__init__.py", "from . import common\n")
    _write(root, "python/common.py")
    _write(root, "python/composition/shared.py")
    _write(root, "python/runtime_contracts/detached.py",
           "from python.composition.shared import VALUE\n")
    _write(root, "python/consumer_sdk/offline.py",
           "from python.runtime_contracts.detached import read\n")
    _write(root, "python/consumer_sdk/transport.py", "from . import held\n")
    _write(root, "python/consumer_sdk/held.py")
    _write(root, "python/runtime_contracts/consumer_services.py", "import importlib\n"
           "def inspect():\n    return importlib.import_module('python.runtime_contracts.formal')\n")
    _write(root, "python/runtime_contracts/formal.py")
    _write(root, "python/owner.py", "from python.composition.shared import VALUE\n")
    _write(root, "gym_envs/__init__.py")
    _write(root, "gym_envs/consumer.py", "from python.runtime_contracts.detached import read\n")
    _write(root, "python/irrelevant.py")


def test_reports_required_path_ownership_and_retained_importers(tmp_path):
    _incumbent_sources(tmp_path)
    report = inspect_consumer_source_ownership(tmp_path)
    offline = report["offline_module_paths"]
    assert set(offline) == {
        "python", "python.common", "python.composition", "python.composition.shared",
        "python.consumer_sdk", "python.consumer_sdk.offline", "python.runtime_contracts",
        "python.runtime_contracts.detached",
    }
    extra = report["additional_connected_client_and_domain_module_paths"]
    assert set(extra) == {
        "python.consumer_sdk.transport", "python.consumer_sdk.held",
        "python.runtime_contracts.consumer_services", "python.runtime_contracts.formal",
    }
    assert set(report["overlapping_required_install_paths"]) == set(offline.values()) | set(extra.values())
    assert report["retained_incumbent_importers"] == {
        "gym_envs.consumer": ["python.runtime_contracts.detached"],
        "python.owner": ["python.composition.shared"],
    }
    assert report["same_path_split"] == "refused"
    assert not report["standalone_distribution_qualified"]


def test_refuses_incomplete_selected_source_closure(tmp_path):
    _incumbent_sources(tmp_path)
    (tmp_path / "python/runtime_contracts/detached.py").unlink()
    with pytest.raises(ValueError, match="unresolved Consumer source import closure"):
        inspect_consumer_source_ownership(tmp_path)
    (tmp_path / "python/consumer_sdk/offline.py").unlink()
    with pytest.raises(ValueError, match="selected Consumer source modules missing"):
        inspect_consumer_source_ownership(tmp_path)
