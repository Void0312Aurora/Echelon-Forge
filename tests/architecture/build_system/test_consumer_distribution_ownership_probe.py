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
    for name in ("echelon_forge_sdk", "echelon_forge_sdk/composition", "echelon_forge_sdk/client", "echelon_forge_sdk/contracts"):
        _write(root, f"{name}/__init__.py")
    _write(root, "echelon_forge_sdk/__init__.py", "from . import common\n")
    _write(root, "echelon_forge_sdk/common.py")
    _write(root, "echelon_forge_sdk/composition/shared.py")
    _write(root, "echelon_forge_sdk/contracts/detached.py",
           "from echelon_forge_sdk.composition.shared import VALUE\n")
    _write(root, "echelon_forge_sdk/client/offline.py",
           "from echelon_forge_sdk.contracts.detached import read\n")
    _write(root, "echelon_forge_sdk/client/transport.py", "from . import held\n")
    _write(root, "echelon_forge_sdk/client/held.py")
    _write(root, "echelon_forge_sdk/contracts/consumer_services.py", "import importlib\n"
           "def inspect():\n    return importlib.import_module('echelon_forge_sdk.contracts.formal')\n")
    _write(root, "echelon_forge_sdk/contracts/formal.py")
    _write(root, "python/owner.py", "from echelon_forge_sdk.composition.shared import VALUE\n")
    _write(root, "gym_envs/__init__.py")
    _write(root, "gym_envs/consumer.py", "from echelon_forge_sdk.contracts.detached import read\n")
    _write(root, "python/irrelevant.py")


def test_reports_required_path_ownership_and_retained_importers(tmp_path):
    _incumbent_sources(tmp_path)
    report = inspect_consumer_source_ownership(tmp_path)
    offline = report["offline_module_paths"]
    assert set(offline) == {
        "echelon_forge_sdk", "echelon_forge_sdk.common", "echelon_forge_sdk.composition", "echelon_forge_sdk.composition.shared",
        "echelon_forge_sdk.client", "echelon_forge_sdk.client.offline", "echelon_forge_sdk.contracts",
        "echelon_forge_sdk.contracts.detached",
    }
    extra = report["additional_connected_client_and_domain_module_paths"]
    assert set(extra) == {
        "echelon_forge_sdk.client.transport", "echelon_forge_sdk.client.held",
        "echelon_forge_sdk.contracts.consumer_services", "echelon_forge_sdk.contracts.formal",
    }
    assert set(report["all_sdk_source_module_paths"]) == set(offline.values()) | set(extra.values())
    assert report["retained_incumbent_importers"] == {
        "gym_envs.consumer": ["echelon_forge_sdk.contracts.detached"],
        "python.owner": ["echelon_forge_sdk.composition.shared"],
    }
    assert report["sdk_internal_source_closure"] == "passed"
    assert not report["standalone_distribution_qualified"]


def test_refuses_incomplete_selected_source_closure(tmp_path):
    _incumbent_sources(tmp_path)
    (tmp_path / "echelon_forge_sdk/contracts/detached.py").unlink()
    with pytest.raises(ValueError, match="unresolved Consumer source import closure"):
        inspect_consumer_source_ownership(tmp_path)
    (tmp_path / "echelon_forge_sdk/client/offline.py").unlink()
    with pytest.raises(ValueError, match="selected Consumer source modules missing"):
        inspect_consumer_source_ownership(tmp_path)


def test_refuses_new_engine_dependency_anywhere_in_sdk(tmp_path):
    _incumbent_sources(tmp_path)
    _write(tmp_path, "echelon_forge_sdk/unused.py", "from python.owner import VALUE\n")
    with pytest.raises(ValueError, match="SDK source closure depends on CMO"):
        inspect_consumer_source_ownership(tmp_path)
