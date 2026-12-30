"""Selected shipped catalog consumed by a real installed native factory.

Invoke outside the checkout with -I -B and the exact wheel being qualified.
The independent expected pin is a test/release selection, not candidate discovery.
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import shutil
import sys
import tempfile
import zipfile


def main(wheel: Path) -> None:
    import ef_py

    assert sys.flags.isolated and "sitecustomize" not in sys.modules
    root = Path(ef_py.__file__).resolve().parent
    assert root.is_relative_to(Path(sys.prefix).resolve())
    assert not Path.cwd().resolve().is_relative_to(root)
    assert not hasattr(ef_py, "SimulationKernel")
    assert not hasattr(ef_py, "WorldBatchRuntime")
    manifest = root / "examples/config/native_airbase_catalog.v1.json"
    definition = root / "examples/config/database/facilities/generic_airbase.json"
    pin = "8e1463dc0530299475bfc3fb232196bfbfb04bfceecf9fb62107c629f7d6123c"
    assert hashlib.sha256(manifest.read_bytes()).hexdigest() == pin
    with zipfile.ZipFile(wheel) as archive:
        for path in (manifest, definition):
            assert archive.read(path.relative_to(root).as_posix()) == path.read_bytes()

    def request(path):
        selected = ef_py.UnitCatalogRequest()
        selected.manifest_path = str(path)
        selected.catalog_id, selected.exact_version = "native.generic_airbase", "1"
        content_pin = ef_py.ResourceContentPin()
        content_pin.profile, content_pin.digest = "raw-file-sha256.v1", pin
        selected.manifest_pin = content_pin
        return selected

    def setup(count):
        value = ef_py.BatchWorldSetupRequest()
        value.seeds = [27 + i for i in range(count)]
        value.time_steps = [0.05] * count
        spawns = []
        for index in range(count):
            spawn = ef_py.WorldSpawnRequest()
            spawn.world_index, spawn.type_name = index, "Generic_Airbase"
            spawn.x = index * 100
            spawns.append(spawn)
        value.spawn_requests = spawns
        return value

    facade = ef_py.RuntimeFacade(2)
    result = facade.admit_unit_catalog(request(manifest))
    assert result.admitted(), result.diagnostic
    assert result.manifest_sha256 == pin and result.definition_count == 1
    try:
        facade.resolve_default_loadout_station(0, "Generic_Airbase", "AIM-120C-7")
    except ValueError as error:
        assert "store_not_loaded" in str(error)
    else:
        raise AssertionError("selected factory fell back to ambient aircraft loadout")
    legacy = ef_py.RuntimeFacade(1)
    assert legacy.load_database(str(root / "examples/config/database"))
    assert legacy.resolve_default_loadout_station(0, "F-16C_Block50", "AIM-120C-7") == 2
    ids = facade.apply_world_setup(setup(2)).entity_ids
    assert len(ids) == 2 and all(ids)
    facade.step_batch()
    with tempfile.TemporaryDirectory(prefix="installed-catalog-") as temporary:
        moved = Path(temporary)
        (moved / "database/facilities").mkdir(parents=True)
        shutil.copyfile(manifest, moved / manifest.name)
        shutil.copyfile(definition, moved / "database/facilities/generic_airbase.json")
        selected = request(moved / manifest.name)
        child = ef_py.RuntimeFacade(1)
        assert child.admit_unit_catalog(selected).admitted()
        (moved / "database/facilities/generic_airbase.json").write_bytes(b"replaced")
        rejected = ef_py.RuntimeFacade(1)
        expected = rejected.native_snapshot_expectation(0)
        assert not rejected.admit_unit_catalog(selected).admitted()
        assert rejected.validate_native_snapshot_expectation(0, expected).current()
        child.resize(2)
        assert all(child.apply_world_setup(setup(2)).entity_ids)
        assert not child.load_database(str(moved))
        expected = child.native_snapshot_expectation(0)
        fork = child.fork_native_branch_if_current(0, expected, "a" * 64, 4)
        assert fork.status == ef_py.RuntimeNativeBranchForkStatus.Forked, fork.diagnostic
        branch = fork.take_branch()
        assert branch is not None
        before = child.native_snapshot_facts(0)
        assert branch.snapshot_facts().state_digest == before.state_digest
        assert branch.step_pilot_actions([])
        saved = branch.checkpoint()
        assert saved is not None and saved.snapshot_facts().state_digest == branch.snapshot_facts().state_digest
        assert child.validate_native_snapshot_expectation(0, expected).current()
    try:
        legacy.native_snapshot_expectation(0)
    except RuntimeError as error:
        assert "built-in or retained selected unit catalog" in str(error)
    else:
        raise AssertionError("legacy mutable database silently gained a retained resource closure")
    assert not any(name in sys.modules for name in ("torch", "stable_baselines3", "tests", "tools"))
    print("Installed exact catalog, same-owner loadout, retained native branch/checkpoint, failure isolation and legacy-transfer refusal passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    main(parser.parse_args().wheel.resolve(strict=True))
